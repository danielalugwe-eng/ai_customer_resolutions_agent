# Data

Everything here is invented for this project, except `external/bitext/`.

| Path | What it is |
|---|---|
| `synthetic/retail_catalogue_18.json` | The first 18 products with prices, options and stock |
| `synthetic/catalogue_additions_2026_12_25.json` | Eight more products, added in December 2026 |
| `product_images/catalogue_18/` | One picture per product. All 26 are AI-generated |
| `manifests/` | Picture reviews, approvals and file fingerprints |
| `exports/` | The list that connects each product option to its picture |
| `external/bitext/` | Licence and description of the Bitext customer-support dataset. The dataset itself is not included |
| `*.py` | The programs that built and checked these files |

The server checks the fingerprint of the catalogue, and of each picture before showing it. A changed file is refused until it is reviewed again, so do not edit these files by hand.
