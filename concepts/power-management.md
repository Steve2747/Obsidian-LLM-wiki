---
title: Power Management
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [power]
summary: Reference for a sailboat's electrical power management and batteries
sources: []
---

# Power Management

A reference for a sailboat's electrical system: batteries, charging, distribution, and measurement.

## Core components
| Component | Role |
|---|---|
| Batteries | Store energy (lithium, AGM, or flooded lead-acid) |
| Charger/regulator | Solar, wind, alternator, or shore power |
| Inverter/charger | Convert shore power to DC or invert to AC |
| Distribution panel | Circuit breakers, fuses, grounds |
| Sensors | Battery monitors (voltage, amperage, state of charge) |

## Battery chemistry
| Type | Pros | Cons |
|---|---|---|
| LiFePO4 (lithium) | High energy density, long cycle life, low self-discharge | Higher upfront cost, needs smart charging |
| AGM | Drop-in for many systems, low maintenance | Heavier, shorter cycle life than lithium |
| Flooded lead-acid | Cheap, proven | Requires watering, lower cycle life |

## Monitoring
- Measure SOC (state of charge), amp-hours in/out, and voltage under load
- A battery monitor with温度/impedance sense helps track health
- Look for: sulfation, swelling, high internal resistance, low capacity

## Wiring and protection
- Right-size conductors; use the correct fuse/circuit-breaker at the battery
- Keep ground loops minimal; star-ground the distribution panel
- Label every breaker, and log each circuit's load

## Manuals
- Manufacturer datasheets (battery, charger, inverter, monitor) are the source of truth
- Keep current revisions in `raw/` and note revisions in the log

## Sources
- Battery and charger manufacturer docs
- ABYC standards (E-11, E-20, E-24)
- Electrical monitoring system documentation
