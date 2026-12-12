# Share dependency checks across P1 features

Correction, semantic analysis and Agent planning share rules for deciding which results remain valid after an edit. Recheck affected dependencies, preserve manual edits and reuse verified results to avoid repeating expensive analysis. When the affected scope is uncertain, rebuild the full plan and require a fresh preview and confirmation instead of merging conflicts automatically.
