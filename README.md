# Spood-scope

**Porius finder v2** (`index.html`): searches iNaturalist for jumping-spider observations that might be *Porius* filed under another name, then lines up the photos for review.

- **Searches:** identified as *Tara* (area, and New Guinea), *Simaethula*, *Simaetha* left at genus, left at tribe Viciriini or subtribe Simaethina, "Porius" in the description, and records already identified as *Porius* (kept separate). Optional: all *Simaetha*, family-level jumping spiders needing ID, all Australian *Tara*.
- **Areas:** Queensland from Rainbow Beach northwards (default), all Queensland, all Northern Territory, northern Queensland and Torres Strait, Wet Tropics, Cape York, all Australia, or any box.
- **Review:** counts first, then a thumbnail grid for fast scanning (or full cards). Mark Porius / maybe / no with P, M, N; marks are saved in your browser and export as CSV.

Runs entirely in the browser using the public iNaturalist API, read-only, about one request a second. Served by GitHub Pages from the `main` branch.
