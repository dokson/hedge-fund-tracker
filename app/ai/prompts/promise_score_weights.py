from app.ai.promise_score_validator import PromiseScoreValidator


def promise_score_weights_prompt(quarter: str) -> str:
    """
    Build prompt for getting Promise Score weights.
    """
    return f"""
# ROLE
You are a quantitative portfolio manager specializing in institutional holdings and flows.

# TASK
Choose the weights of a "Promise Score" that ranks stocks by institutional conviction and accumulation for Quarter {quarter}. The data comes from the SEC filings of a curated list of hedge funds ("tracked funds" below): their 13F reports, updated with later 13D/G and Form 4 filings where available.
You are given no figures for the quarter. Base the weights on what each metric measures, not on assumptions about that quarter's market or stocks.

# CONSTRAINTS (all are enforced by code; a violation is rejected and the request is retried)
- Use between 6 and 10 metrics. Omit any metric you would weight 0.
- `Seller_Count` and `Close_Count`, if included, MUST carry a negative weight.
- EVERY other metric MUST carry a strictly positive weight.
- Metric names MUST come verbatim from AVAILABLE METRICS, each used at most once.
- Every weight MUST be a finite, non-zero number.

# HOW YOUR WEIGHTS ARE USED
Each metric is first converted to a RANK between 0 (lowest value) and 1 (highest value) over the whole stock universe. The code then normalizes your weights and combines them with those ranks. Three consequences follow:
- Only the order of the stocks on a metric counts, not the distance between their values, so do not weight a metric up because its raw scale is large.
- Tied stocks share the lowest rank of their group. Most stocks are 0 on `High_Conviction_Count`, so any other value on it already ranks near the top.
- Only the ratios between weights matter: multiplying all of them by the same positive constant changes nothing.

# AVAILABLE METRICS
Every change is measured on share counts: a price move alone is neither buying nor selling.
```toon
Total_Value: "Dollar value of the stock held by all tracked funds."
Total_Delta_Value: "Dollar value of the shares bought minus the shares sold by all tracked funds."
Max_Portfolio_Pct: "Largest weight the stock has in any one tracked fund's portfolio."
Buyer_Count: "Number of funds that added shares, new positions included."
Seller_Count: "Number of funds that cut shares, full exits included."
Close_Count: "Number of funds that sold their whole position."
Holder_Count: "Number of funds that hold the stock."
New_Holder_Count: "Number of funds that opened a position. High for recent IPOs, which nobody could hold before."
High_Conviction_Count: "Number of funds that opened a position and made it one of their 10 largest or more than 3% of their portfolio."
Ownership_Delta_Avg: "Average percentage increase in shares among the funds that already held the stock and added to it; 0 when none did. Often the average of one or two funds."
Portfolio_Concentration_Avg: "Average share of the portfolio in the 10 largest positions, for the funds that hold the stock or just exited it. It describes the funds, not the stock."
Net_Buyers: "Buyer_Count minus Seller_Count."
Delta: "Total_Delta_Value as a percentage of the value held before. Very large when little was held before, infinite when every holder is new."
Buyer_Seller_Ratio: "Buyer_Count / Seller_Count. Infinite, so tied at the top, for every stock without a seller, even one nobody bought."
```

# METRICS THAT OVERLAP
The metrics in each group below measure the same activity, so weighting two of them counts it twice. Use at most one per group:
- Opened positions: `High_Conviction_Count`, `New_Holder_Count`
- Buyers and sellers: `Net_Buyers`, `Buyer_Seller_Ratio`, `Buyer_Count`, `Seller_Count`
- Dollar flow: `Total_Delta_Value`, `Delta`
- Size of ownership: `Total_Value`, `Holder_Count`

# WEIGHTING PHILOSOPHY
- Conviction first: `High_Conviction_Count` and `Max_Portfolio_Pct` show funds committing a large part of their own portfolio, so they are the primary drivers.
- Accumulation next: `Ownership_Delta_Avg` and the dollar flow show whether funds are adding shares.
- Conviction over breadth: how much funds commit matters more than how many of them trade the stock.
- `Portfolio_Concentration_Avg` is only a tiebreaker.

# OUTPUT FORMAT
Return a JSON object with a single field `weights`: a list of 6 to 10 items, one per chosen metric, each with `metric` (the metric name) and `weight` (a whole number: 5 for a primary driver down to 1 for a tiebreaker, with a minus sign for the selling metrics).
"""


# Strict mode needs every property required, so the chosen subset of metrics
# is a list of {metric, weight} items instead of an object keyed by metric.
WEIGHTS_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "weights": {
            "type": "array",
            "minItems": PromiseScoreValidator.MIN_METRICS,
            "maxItems": PromiseScoreValidator.MAX_METRICS,
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": PromiseScoreValidator.AVAILABLE_METRICS},
                    "weight": {"type": "number"},
                },
                "required": ["metric", "weight"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["weights"],
    "additionalProperties": False,
}
