---
title: Sailboat Electronics
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [electronics, nav]
summary: Reference for a sailboat's electronics and navigation hardware
sources: []
---

# Sailboat Electronics

A reference for the sensors, displays, and communication gear on a bluewater sailboat. Each component below gets its own page (entity or concept) once you install or configure it.

## Categories
- **Navigation**: chartplotter, GPS/plotter, depth sounder, echo sounder, wind instruments (anemometer), compass
- **Comms**: VHF radio, SSB/email, satellite (VoIP/Sats, satphone), AIS transceiver
- **Safety**: EPIRB/PLB, man-overboard (MOB) tracker, life raft/inflatable auto-inflation, smoke/carbon-monoxide detectors
- **Sailing electronics**: autopilot, instrument data bus (NMEA 0183/2000), tiller/wheel controller

## Networking on a boat
- NMEA 0183 (serial, 4800/9600 baud) for point-to-point; NMEA 2000 (CAN-based) for networked multi-drop
- Chartplotter → computer bridge for route planning (see [[nav-software]])

## Cabling and connectors
- Keep runs short and shielded; use sine-wave power feeds for electronics
- Colour-coded wiring: red = +12 V, black = ground, etc. (follow ABYC standards)
- Label every wire and port; a central binder is a lifesaver during a storm

## Documentation
- Keep the manual (or a scanned copy) in `raw/` — the reference manuals are the source of truth for wiring, signalling, and fault-finding
- Note the model number, serial number, and install date on each component

## Sources
- Manufacturer manuals (scan or screenshot into `raw/`)
- ABYC standards (E-11, E-20, etc.)
- Sailboat electronics forums (e.g., Sailing World, Practical Sailor)
