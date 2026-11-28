# Peakfuel Visibility & Metric Definitions

This document defines the metrics, mathematical formulations, weighting assumptions, comparison windows, and cause attribution rules for Peakfuel quick-commerce analytics. Both the Morning Dashboard page and the Grounded Ask-box use a single shared implementation of these definitions (`src/metrics/`).

---

## 1. Core Definitions

### 1.1 First Screen
On quick-commerce dark-store apps (Blinkit, Zepto, Instamart) and the QuickShelf platform, **first screen** corresponds strictly to positions **1 through 8** on the Search Engine Results Page (SERP):
$$\text{First Screen} = \{ \text{listing} \mid \text{position} \in [1, 8] \}$$

Any product appearing at position $\ge 9$ is considered second/third screen and does not contribute to first-screen visibility.

### 1.2 Slot Types: Owned vs Rented
QuickShelf returns sponsored ad placements mixed with organic search results.
- **Organic (Owned)**: `sponsored == false`. Earned visibility resulting from search relevance, catalog ranking, and customer demand.
- **Sponsored (Rented)**: `sponsored == true`. Paid placement. Ceases immediately when ad campaigns pause or ad budget depletes.

Per `BACKGROUND.md`, owned and rented visibility must **never** be collapsed into an undifferentiated aggregate:
$$\text{Slots}_{\text{organic}} = \sum_{pos=1}^{8} \mathbb{I}(\text{brand} == \text{"Peakfuel"} \land \neg \text{sponsored})$$
$$\text{Slots}_{\text{sponsored}} = \sum_{pos=1}^{8} \mathbb{I}(\text{brand} == \text{"Peakfuel"} \land \text{sponsored})$$
$$\text{Slots}_{\text{total}} = \text{Slots}_{\text{organic}} + \text{Slots}_{\text{sponsored}}$$

### 1.3 Cell-Level Visibility
A **cell** is defined by the tuple $(store, keyword, day)$. The cell-level visibility is the fraction of first-screen slots occupied by Peakfuel:
$$V_{\text{organic}}(s, k, d) = \frac{\text{Slots}_{\text{organic}}(s, k, d)}{8}$$
$$V_{\text{sponsored}}(s, k, d) = \frac{\text{Slots}_{\text{sponsored}}(s, k, d)}{8}$$
$$V(s, k, d) = V_{\text{organic}}(s, k, d) + V_{\text{sponsored}}(s, k, d)$$

---

## 2. Aggregations: Ratio of Sums & Search Weighting

### 2.1 Keyword Search Volume Weighting
Searches have widely different customer reach. For instance, "protein bar" may see 92,000 monthly searches, while "matcha powder" sees 2,400. Losing visibility on a 92k search has ~38x greater commercial impact.

Every keyword $k$ carries a monthly search weight $w_k = \text{monthly\_searches}_k$, discovered dynamically from `GET /v1/keywords`.

### 2.2 Store Weighting Assumption & Canonical Store Resolution
QuickShelf does **not** provide per-store customer footfall, orders, or GMV.
- **Equal Dark-Store Weighting**: In the absence of dark-store traffic distribution, all dark stores within a keyword are weighted equally.
- **Canonical Store De-duplication**: If two stores $S_A$ and $S_B$ share the exact same physical coordinates and exhibit identical SERP product rankings across all queries, they represent the same physical dark store (an alias). To prevent double-counting that trade area, exactly one canonical store is retained:
  $$\mathcal{S}_{\text{canonical}} = \{ s \in \text{Stores} \mid s = \text{canonical}(s) \}$$

### 2.3 Aggregated Visibility Formula (Ratio of Sums)
Aggregations across keywords, stores, or days are computed as a **ratio of sums** over trusted, measured cells $\mathcal{M}$:
$$V_{\text{agg}} = \frac{\sum_{(s, k, d) \in \mathcal{M}} \text{Slots}_{\text{Peakfuel}}(s, k, d) \times w_k}{8 \times \sum_{(s, k, d) \in \mathcal{M}} w_k}$$

- **Zero vs Unmeasured**: Missing or untrusted cells are **never** treated as zero. If a cell was not measured, it is excluded from both the numerator and the denominator, and the aggregate explicitly reports its coverage metric.

### 2.4 Coverage
For any aggregated scope $\mathcal{T}_{\text{planned}}$ (the set of all planned canonical cells):
$$\text{Coverage} = \frac{|\mathcal{M}|}{|\mathcal{T}_{\text{planned}}|}$$

For first-screen metrics, cells with `status == "partial"` where Page 1 was successfully fetched are validly measured for positions 1–8 and are included in the first-screen metric with coverage noted.

---

## 3. Temporal Comparisons

### 3.1 Latest Trusted Day ("Today")
"Today" is defined strictly as the **latest date with trusted data in the database**, never the system wall clock.

### 3.2 Comparison Windows
1. **Latest Day vs Prior 7-Day Average**:
   $$\Delta_{\text{day\_vs\_7d}} = V(\text{latest\_day}) - \frac{1}{7} \sum_{i=1}^{7} V(\text{latest\_day} - i)$$
2. **Last 7 Days vs Previous 7 Days (Week-over-Week)**:
   $$\Delta_{\text{WoW}} = \text{Avg}_{d \in [T-6, T]} V(d) - \text{Avg}_{d \in [T-13, T-7]} V(d)$$

---

## 4. Competitor Dynamics & Cause Attribution

### 4.1 Competitor Visibility
For each competitor brand $B \in \{\text{Cocobloom}, \text{Brawn}, \text{Nutrova}, \text{Grainly}, \text{FitFolk}\}$:
$$\text{Slots}_B(s, k, d) = \sum_{pos=1}^{8} \mathbb{I}(\text{brand} == B)$$
Tracked separately for organic and sponsored slots.

### 4.2 Where We Lost Ground
A cell $(s, k)$ is considered to have **lost ground** on day $d$ if:
$$\Delta \text{Slots}(s, k) = \text{Slots}_{\text{Peakfuel}}(s, k, d) - \overline{\text{Slots}}_{\text{Peakfuel}}(s, k, \text{prior\_7d}) < 0$$

Cells are ranked by **impact**:
$$\text{Impact}(s, k) = |\Delta \text{Slots}(s, k)| \times w_k$$

### 4.3 Cause Attribution Priority Order
When Peakfuel loses first-screen slots, the cause is attributed using a deterministic priority hierarchy based on quick-commerce operating realities:

1. **`OUT_OF_STOCK` (Highest Priority)**:
   - *Rationale*: Per `BACKGROUND.md`, always check stock before blaming competition. If a product cannot be delivered, the ranking algorithm will demote or omit it.
   - *Condition*: A Peakfuel product that was present in positions 1–8 during the prior 7 days is currently marked `in_stock == false` at store $s$ on day $d$.
2. **`COMPETITOR_SPONSORED`**:
   - *Rationale*: Paid search displacement. A competitor placed a paid ad in positions 1–8 where Peakfuel previously appeared.
   - *Condition*: A competitor's sponsored slots in positions 1–8 increased by $\ge 1$. The specific competitor brand is tagged.
3. **`COMPETITOR_ORGANIC`**:
   - *Rationale*: Organic algorithmic displacement. A competitor's earned relevance or popularity overtook Peakfuel.
   - *Condition*: A competitor's organic slots in positions 1–8 increased by $\ge 1$.
4. **`OWN_AD_CHANGE`**:
   - *Rationale*: Self-inflicted visibility drop from bidding or budget changes.
   - *Condition*: Peakfuel sponsored slots decreased while stock is healthy and competitors did not increase sponsored count.
5. **`UNEXPLAINED`**:
   - *Rationale*: Algorithmic shuffle or multi-factor movements.

---

## 5. Noise-Aware Out-of-Stock (OOS) Classification
- **Flicker Baseline**: Single-day OOS blips occur randomly at a baseline rate of ~8% due to temporary dark-store inventory reconciliation or bin-locking.
- **Persistent Stockout Rule**: A product is classified as a genuine stock issue only if it is marked `in_stock == false` at the same store for **$\ge 3$ consecutive measured days**.
- **Impact Weighting**: Persistent stockouts are weighted by $\sum_{k \ni p} w_k$ to highlight the high-volume products inflicting real GMV loss.
