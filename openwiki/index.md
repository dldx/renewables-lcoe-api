---
okf_version: "0.1"
---

# Renewable LCOE & Project Finance API Knowledge Base

Welcome to the `openwiki/` knowledge bundle for **Renewable LCOE API** (`renewable-lcoe-api`).

This repository implements a high-performance, period-by-period project-finance discounted cash flow (DCF) engine and FastAPI service for utility-scale clean power technologies (Solar PV, Onshore Wind, Offshore Wind, Floating Offshore Wind, and BESS).

## Core Documentation

* [Project Finance DCF Architecture](/concepts/project-finance-dcf-engine.md) - DSCR sculpting, debt sizing, tax shields, and root-finding tariff calculation.
* [Audited Cost Basis and Rate-Sweep Harness](/concepts/audited-cost-basis.md) - Pinning physical costs to the Green Rates audited table (with provenance), the sourced DESNZ load factors, connection charges and contract terms, the borrowing-cost x green-discount sweep, why the discount is a pass-through rather than a WACC subtraction, refusals for unpriced bins, and the regression that reproduces DESNZ's published 2030 LCOE.* [Technology Schemas & Calibration](/concepts/technology-schemas.md) - DESNZ 2023/2024 generation costs, UK CfD strike prices, and technology defaults.
* [API & Gradio Interface](/endpoints/fastapi-and-gradio.md) - OpenAPI endpoints, cashflow CSV/JSON exports, and interactive UI.
* [Open Datasets & GIS](/data/gis-and-capacity-factors.md) - Global Solar Atlas raster geotiff processing and UK energy data integrations.
