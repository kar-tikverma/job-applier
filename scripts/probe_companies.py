"""Check which company slugs exist on each ATS and how many matching India jobs they have.

Usage: python scripts/probe_companies.py
Read-only: only GET requests to public job-board APIs.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from jobapplier import sources  # noqa: E402
from jobapplier.config import load_config  # noqa: E402

CANDIDATES = {
    "greenhouse": """
phonepe razorpay cred groww swiggy meesho freshworks postman browserstack chargebee zeta sprinklr druva
thoughtspot whatfix hasura juspay clevertap mindtickle databricks cloudflare elastic mongodb twilio okta
datadog gitlab hashicorp confluent samsara coinbase pinterest lyft dropbox grammarly toast doordash
instacart figma asana brex stripe airbnb vercel gitlab netskope nutanix purestorage rubrik zscaler
sumologic newrelic pagerduty fivetran dbtlabs airtable amplitude mixpanel segment lacework wiz
thoughtworks tekion innovaccer pharmeasy dunzo urbancompany zepto navi slice jar sharechat dream11
mpl nykaa lenskart ola olaelectric rapido acko cars24 spinny delhivery shadowfax bharatpe
mobikwik paytm moengage webengage netcore leadsquared yellowai gupshup exotel kaleyra haptik
cohesity commvault veeam sailpoint cyberark tenable rapid7 crowdstrike sentinelone
cisco juniper arista infoblox f5 vmware nvidia qualcomm
""".split(),
    "lever": """
palantir paytm cred meesho upgrad zeta spotify netflix highspot plaid outreach gojek
shopify mindtickle atlan whatfix ola lendingkart khatabook zomato dream11 mpl
""".split(),
    "ashby": """
openai ramp notion linear retool deel rippling mercury runway ashby posthog supabase
cursor anthropic perplexity cohere scale harvey clay decagon sierra glean
""".split(),
}


def probe(args):
    ats, slug, cfg = args
    try:
        with httpx.Client(timeout=15, headers={"User-Agent": "job-applier/0.1"}) as c:
            jobs = sources.FETCHERS[ats](c, slug)
    except Exception:
        return ats, slug, None, 0, 0
    india = [j for j in jobs if sources.is_india(j.location)]
    match = [j for j in jobs if sources.passes_filters(j, cfg)]
    return ats, slug, len(jobs), len(india), len(match)


def main() -> None:
    cfg = load_config()
    tasks = [(ats, s, cfg) for ats, slugs in CANDIDATES.items() for s in dict.fromkeys(slugs)]
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(probe, tasks))
    print(f"{'ats':<11}{'slug':<16}{'total':>6}{'india':>7}{'matching':>9}")
    for ats, slug, total, india, match in sorted(results, key=lambda r: (-r[4], r[0], r[1])):
        if total is None:
            continue
        print(f"{ats:<11}{slug:<16}{total:>6}{india:>7}{match:>9}")
    dead = [f"{a}/{s}" for a, s, t, *_ in results if t is None]
    print(f"\nnot found / error ({len(dead)}):", ", ".join(dead))


if __name__ == "__main__":
    main()
