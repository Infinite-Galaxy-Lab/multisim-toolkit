"""Drawing graph invariants observed in Multisim 14 projects."""

from collections import Counter
from math import isfinite

import msxml


SYMBOL_TAGS = {"CIITSymbolComp", "CIITAnimationSymbolComp", "CVirtualConnector"}
CONNECTOR = "CIITPinConnectorComp"
PIN = "CODPinComp"
WIRE = "CIITLinkComp"
LABEL = "CODNodeTextComp"


def object_id(obj):
    return obj.getparent().get("ID")


def point(x, y):
    xy = float(x), float(y)
    if not all(map(isfinite, xy)):
        raise ValueError(f"invalid coordinate {xy}")
    return tuple(round(value, 3) for value in xy)


def center(pin):
    return point(pin.get("CenterX"), pin.get("CenterY"))


def junction_center(pin):
    return point(*msxml.apply(msxml.matrix(pin), *center(pin)))


def wire_points(wire, *, sheet=True):
    transform = msxml.matrix(wire)
    local = [point(item.get("X"), item.get("Y"))
             for item in wire.findall("Points/Item")]
    return [point(*msxml.apply(transform, *xy)) for xy in local] if sheet else local


def links(obj, container="ConnectList"):
    return [item.get("ID") for item in obj.findall(f"{container}/Item")]


class Drawing:
    def __init__(self, root):
        diagrams = list(root.iter("CIITDiagram"))
        if len(diagrams) != 1:
            raise ValueError(f"expected one CIITDiagram, found {len(diagrams)}")
        self.diagram = diagrams[0]
        self.objects = self.diagram.find("Components/CODComposite/Objects")
        self.refs = self.diagram.find("Components/CODComposite/ReferencedComponents")
        self.elements = self.diagram.find("Elements")
        if any(value is None for value in (self.objects, self.refs, self.elements)):
            raise ValueError("diagram lacks Objects, ReferencedComponents or Elements")
        self.ci = {i.get("CiID"): i[0] for i in self.elements if len(i)}
        self.by_id = {}
        self.duplicates = set()
        for item in self.diagram.iter("Item"):
            key = item.get("ID")
            if key is None or not len(item):
                continue
            if key in self.by_id:
                self.duplicates.add(key)
            self.by_id[key] = item[0]
        self.wires = self.objects.findall(f"Item/{WIRE}")
        self.symbols = [item[0] for item in self.objects
                        if len(item) and item[0].tag in SYMBOL_TAGS]
        self.connectors = {}
        for symbol in self.symbols:
            for pin in symbol.iter("CIITPinSymbolComp"):
                for connector in pin.findall(f"Objects/Item/{CONNECTOR}"):
                    self.connectors[object_id(connector)] = (symbol, pin, connector)

    def refdes(self, symbol):
        return msxml.refdes(symbol, self.ci.get(symbol.get("CiComponent")))

    def node_name(self, key):
        node = self.ci.get(key)
        return msxml.text(node.get("LocalName")) if node is not None and node.tag == "CiNode" else None

    def errors(self):
        errors = [f"duplicate drawing object ID {key}" for key in sorted(self.duplicates)]
        registrations = Counter((item.get("ID"), item.get("Class")) for item in self.refs if not len(item))
        use = Counter(wire.get(attr) for wire in self.wires for attr in ("Connect1", "Connect2"))
        peer_names = {}

        def check(condition, message):
            if not condition:
                errors.append(message)
            return condition

        for key, tag in registrations:
            obj = self.by_id.get(key)
            check(obj is not None and obj.tag == tag, f"invalid registration {tag} {key}")
            check(registrations[key, tag] == 1, f"duplicate registration {tag} {key}")

        for key, obj in self.ci.items():
            if obj.tag == "CiPort":
                component = self.ci.get(obj.get("Component"))
                check(component is not None and component.tag == "CiComponent" and
                      any(port.get("CiID") == key for port in component.findall("Ports/Item")),
                      f"port {key}: missing component or component backlink")

        for symbol in self.symbols:
            key = object_id(symbol)
            component = self.ci.get(symbol.get("CiComponent"))
            check(component is not None and component.tag == "CiComponent",
                  f"{self.refdes(symbol) or key}: symbol is missing its CiComponent")

        for wire in self.wires:
            key = object_id(wire)
            node_name = self.node_name(wire.get("Node"))
            check(node_name is not None, f"wire {key}: invalid Node {wire.get('Node')}")
            label_id = wire.get("NodeText")
            # Multisim can save an unlabelled wire added in the GUI as just an
            # Objects entry. Generated wires always carry both registrations.
            if label_id is not None:
                check(registrations[key, WIRE] == 1, f"wire {key}: missing unique registration")
            if label_id is not None:
                label = self.by_id.get(label_id)
                check(label is not None and label.tag == LABEL and
                      registrations[label_id, LABEL] == 1 and links(label, "Links").count(key) == 1,
                      f"wire {key}: inconsistent NodeText {label_id}")
            try:
                shape = wire_points(wire)
                local = wire_points(wire, sheet=False)
            except (TypeError, ValueError) as exc:
                errors.append(f"wire {key}: invalid Points ({exc})")
                continue
            if not check(bool(shape), f"wire {key}: no Points"):
                continue
            if len(shape) == 1:
                # Multisim saves directly touching component pins as a one-point wire.
                # The normal endpoint checks below still verify both pin coordinates.
                peers = []
                for attr in ("Connect1", "Connect2"):
                    endpoint = self.by_id.get(wire.get(attr))
                    peers.extend(links(endpoint) if endpoint is not None else ())
                check(len(peers) == 2 and len(set(peers)) == 2 and
                      all(peer in self.connectors for peer in peers),
                      f"wire {key}: a single point requires two distinct, touching connectors")
            for attr, index in (("Connect1", 0), ("Connect2", -1)):
                end_id = wire.get(attr)
                end = self.by_id.get(end_id)
                where = f"wire {key} {attr} ({end_id})"
                if not check(end is not None and end.tag == PIN and
                             end.getparent().getparent() is self.refs,
                             f"{where}: endpoint must be defined in ReferencedComponents"):
                    continue
                check(use[end_id] == 1, f"{where}: endpoint shared by {use[end_id]} wire ends")
                try:
                    check(center(end) in (shape[index], local[index]),
                          f"{where}: endpoint center {center(end)} differs from wire point {shape[index]}")
                except (TypeError, ValueError) as exc:
                    errors.append(f"{where}: invalid endpoint center ({exc})")
                partners = links(end)
                if not check(len(partners) == 1, f"{where}: expected one peer, found {len(partners)}"):
                    continue
                peer_id, = partners
                peer = self.by_id.get(peer_id)
                if not check(peer is not None, f"{where}: missing peer {peer_id}"):
                    continue
                check(end.find("ConnectList/Item").get("Class") == peer.tag and
                      sum(i.get("ID") == end_id and i.get("Class") == PIN
                          for i in peer.findall("ConnectList/Item")) == 1,
                      f"{where}: broken backlink or class at {peer_id}")
                check(registrations[peer_id, peer.tag] == 1, f"{where}: peer {peer_id} is unregistered")
                if peer_id in self.connectors:
                    symbol, pin, connector = self.connectors[peer_id]
                    ref, pin_name = self.refdes(symbol), msxml.text(pin.get("PinName"))
                    xy = msxml.pin_abs(connector, stop=symbol.tag)
                    check(shape[index] == xy, f"{where}: {ref}.{pin_name} is at {xy}, wire ends at {shape[index]}")
                    port_id = pin.get("PortID")
                    port = self.ci.get(port_id)
                    component = self.ci.get(symbol.get("CiComponent"))
                    check(port is not None and port.tag == "CiPort" and
                          port.get("Component") == symbol.get("CiComponent") and
                          component is not None and component.find(f"Ports/Item[@CiID='{port_id}']") is not None,
                          f"{where}: {ref}.{pin_name} has inconsistent electrical port {port_id}")
                    if port is not None and port.tag == "CiPort":
                        port_nodes = [n.get("CiID") for n in port.findall("Nodes/Item")]
                        check(node_name is not None and node_name in [self.node_name(n) for n in port_nodes],
                              f"{where}: {ref}.{pin_name} is on a different electrical net")
                        for node_id in port_nodes:
                            node = self.ci.get(node_id)
                            check(node is not None and node.find(f"Ports/Item[@CiID='{port_id}']") is not None,
                                  f"{where}: electrical node {node_id} lacks port backlink {port_id}")
                elif peer.tag == PIN and peer.getparent().getparent() is self.objects:
                    check(shape[index] == junction_center(peer),
                          f"{where}: wire misses junction {peer_id} at {junction_center(peer)}")
                    check(len(links(peer)) >= 3, f"junction {peer_id}: fewer than three wire ends")
                    if peer_id in peer_names:
                        check(peer_names[peer_id] == node_name, f"junction {peer_id}: joins different electrical nets")
                    peer_names[peer_id] = node_name
                else:
                    errors.append(f"{where}: peer {peer_id} is neither a connector nor a junction")

        for key, obj in self.by_id.items():
            if key in self.connectors or (obj.tag == PIN and obj.getparent().getparent() is self.objects):
                partners = links(obj)
                check(len(partners) == len(set(partners)), f"{obj.tag} {key}: duplicate endpoint reference")
                if key in self.connectors:
                    check(len(partners) <= 1, f"connector {key}: has multiple direct wire endpoints")
                for end_id in partners:
                    end = self.by_id.get(end_id)
                    check(use[end_id] == 1 and end is not None and links(end) == [key],
                          f"{obj.tag} {key}: invalid endpoint backlink {end_id}")
            elif obj.tag == PIN and obj.getparent().getparent() is self.refs:
                check(use[key] == 1, f"endpoint {key}: referenced by {use[key]} wire ends")
            elif obj.tag == LABEL and obj.getparent().getparent() is self.objects:
                for wire_id in links(obj, "Links"):
                    wire = self.by_id.get(wire_id)
                    check(wire is not None and wire.tag == WIRE and wire.get("NodeText") == key,
                          f"label {key}: invalid wire backlink {wire_id}")
        return list(dict.fromkeys(errors))

    def require_valid(self):
        errors = self.errors()
        if errors:
            detail = "\n  ".join(errors[:15])
            raise ValueError(f"drawing validation failed ({len(errors)} issues):\n  {detail}")
