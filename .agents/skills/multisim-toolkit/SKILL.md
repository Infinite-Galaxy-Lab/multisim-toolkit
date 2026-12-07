---
name: multisim-toolkit
description: Inspect existing Multisim 14 .ms14 schematics, audit or adjust their layout and shared junctions, prepare parameter variants, or run Multisim transient measurements. Use when the task concerns a Multisim project and its drawings or probe data.
---

# Multisim Toolkit

Use the toolkit checkout containing `ms14.py`, `tools/`, and `requirements.txt`. In the bundled checkout, the toolkit root is three levels above this skill directory. Run commands from the toolkit root or use absolute paths to the scripts. See [README](../../../README.md) for installation and command syntax.

## Inspect an existing project

- Decode with `python ms14.py decode INPUT.ms14 OUTPUT.xml`. Choose a new output in a working directory. Keep the source project and the original experiment notes, screenshots, and backups.
- Run `python ms14.py validate OUTPUT.xml` and `python tools/inspect_project.py OUTPUT.xml`. Use `--nets` to see network IDs and `--pins REF` to look up pin coordinates. For a review-only request, put the XML and optional preview in a temporary directory.
- Use `tools/preview_layout.py` to see the drawn geometry and `tools/layout_audit.py` for spans, wire lengths, bends and junction counts. Describe a layout PNG as a script-generated drawing preview. Use native Multisim captures for waveform figures when the task requires them.

## Adjust the schematic

- Copy `examples/layout_tables.py` to a work directory and fill in `LAYOUT` to move symbols while preserving the native wire references. Set rotations or mirrors in Multisim. Use `NET_WIRES` for a full reroute only when each drawn network has an unambiguous name and the table covers all drawn nets. Use move-only mode or edit the branches in Multisim when several native node IDs share a name.
- Place related components together. Align pins along short orthogonal tracks and reuse a junction where branches of the same net meet. `REUSE_TRUNKS = True` shares overlapping collinear spans within a net. Keep unrelated tracks and pin labels visually distinct. See [layout rules](../../../docs/05-版面设计原则.md).
- Run `tools/relayout.py` with a trusted `--layout` Python file and explicit `--input` and `--output`. Preview the result and compare with `layout_audit.py`. Encode with `python ms14.py encode NEW.xml NEW.ms14`, which validates structure before writing. State whether you verified the new file structurally or also opened it and checked the simulation in Multisim.

## Change parameters or run a simulation

- Use `tools/set_params.py --list --refs REF` on unfamiliar projects to identify the slot. The bundled `--pot` patch is specific to the common-emitter example's interactive 100 kΩ model.
- Query registered probes with `tools/probe_outputs.ps1`. For measurements use `tools/run_transient.ps1` under 32-bit Windows PowerShell on a Windows host with Multisim installed. See the [COM notes](../../../docs/02-COM接口速查.md). Report only measurements obtained from the requested project and settings.
