# Mobi Transit Explorer Product Spec (v2)

## Purpose

Mobi Transit Explorer turns nine and a half years of public Mobi trip data (2017–2026, 8.76M+ countable rides) into an interactive story about how bike share works in Vancouver and how messy public data becomes trustworthy numbers. It is a portfolio case study demonstrating data engineering (Python + DuckDB pipeline, dimensional modeling, data-quality discipline) and data-product craft (design, cartography, honest analytics) in one artifact.

## Audience

- Mobi by Rogers — the product should read as genuine knowledge of, and affection for, their system.
- Data engineering hiring panels — the pipeline, star schema, and generated quality report are the evidence.
- Urbanism and civic-tech readers who want the story of the network.

## Positioning

Live at `https://mobi-transit-explorer.adnanreza.com`. First person where it earns it: built from living car-free in Vancouver and riding this network. Quiet, editorial, Apple-inspired visual language — big typography, hairline rules, one blue accent with full dark-mode parity, no dashboard tropes. Every number on screen is derived from generated artifacts; nothing is hand-written or estimated silently.

## Current capabilities

- Hero and overview: display-scale statement plus stat row (trips, distance, active stations, e-bike share) and summary charts from `meta.json` and core aggregates.
- Nine Years story: eight data-driven chapters (growth, seasonality, pandemic, e-bike adoption, weather, wildfire smoke, leisure vs utility, membership mix), each a derived headline, hand-built SVG chart, and cited caption.
- Forecast & Flows: an out-of-sample weather ridership model with an interactive day picker, plus hourly station flows and implied daily rebalancing.
- Interactive map: MapLibre GL on the OpenFreeMap basemap; 265 stations with trips in the trailing 12 months and a known location (262 currently listed plus 3 off-list drawn at their last listed location), sized by any year's volume, three colour modes (connector score, leisure share, transit coverage), transit-distance filtering, station finder, and shareable URL state.
- Station profiles: connector score with component breakdown, per-year history, top destinations, docks, nearest rapid transit, first-seen date, and ICBC cyclist crash context.
- Signals & Personal Requests: rule-based operational findings citing their evidence numbers, plus four concrete network requests backed by trip and transit-coverage data.
- Methodology: first-person data-engineering case study with the generated pipeline funnel, drift catalogue, station-list accounting, air-quality coverage notes, and link to the committed data-quality report.

## Principles

- The app is static; the pipeline runs locally and its artifacts are committed.
- Flag, don't delete: aggregates exclude only the flags that invalidate them.
- Unknown source drift stops the pipeline until a human maps it.
- Every feature ships through the branch lifecycle in `docs/feature-lifecycle.md`, specced in `docs/features/`.
