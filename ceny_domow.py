import requests
import json
import pandas as pd
import time
from datetime import datetime
import re

# Replace with your free Apify API token
APIFY_TOKEN = ""
ZILLOW_ACTOR = ""


# --- SCRAPER ---
def scrape_zillow_zip(zip_code="94513", max_items=10):
    """
    Scrape Zillow listings by ZIP code using Apify actor.
    Waits until the run finishes before downloading results.
    Returns the JSON data.
    """
    # Start the actor
    url = f"https://api.apify.com/v2/acts/{ZILLOW_ACTOR}/runs?token={APIFY_TOKEN}"
    payload = {
        "zipCodes": [zip_code],
        "maxItems": max_items
    }

    response = requests.post(url, json=payload)
    run_data = response.json()

    run_id = run_data.get("data", {}).get("id")
    if not run_id:
        print("❌ Failed to start scrape:", run_data)
        return None

    print(f"▶️ Started run {run_id} for ZIP {zip_code} ... waiting for results")

    # Poll run status until it's finished
    status_url = f"https://api.apify.com/v2/actor-runs/{run_id}"
    while True:
        status_resp = requests.get(status_url).json()
        status = status_resp.get("data", {}).get("status")

        if status in ["SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"]:
            print(f"ℹ️ Run finished with status: {status}")
            break

        print("⏳ Still running... waiting 10s")
        time.sleep(10)

    if status != "SUCCEEDED":
        print("❌ Run did not succeed, exiting.")
        return None

    # Get dataset ID
    dataset_id = status_resp.get("data", {}).get("defaultDatasetId")
    if not dataset_id:
        print("❌ No dataset ID found")
        return None

    # Download results
    dataset_url = f"https://api.apify.com/v2/datasets/{dataset_id}/items?token={APIFY_TOKEN}"
    data = requests.get(dataset_url).json()

    # Save results to JSON file
    filename = f"zillow_{zip_code}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    print(f"✅ Saved {len(data)} listings for {zip_code} into {filename}")
    return data

# --- PARSER ---
def parse_zillow_data_to_csv(data, output_file,
                             cap_rate_threshold=0.05,
                             grm_threshold=20):
    """
    Parse Zillow JSON data into CSV with investment metrics.
    Includes Cap Rate, GRM, Price per SqFt, bargain score, sorted by investment potential.
    """
    if not data:
        print("⚠️ No data to parse")
        return

    rows = []
    for d in data:
        home_info = d.get("hdpData", {}).get("homeInfo", {})

        # Extract priceChange from flexFieldText if present
        price_change = 0
        flex_text = home_info.get("flexFieldText", "")
        content_type = home_info.get("contentType", "")
        if content_type == "priceCut" and flex_text:
            match = re.search(r"Price cut: \$([\d,]+)", flex_text, re.IGNORECASE)
            if match:
                price_change = int(match.group(1).replace(",", ""))

        price = home_info.get("price") or d.get("unformattedPrice") or 0
        rent = home_info.get("rentZestimate") or 0
        living_area = home_info.get("livingArea") or d.get("area") or 0
        tax_value = home_info.get("taxAssessedValue") or 0

        cap_rate = round((rent * 12) / price, 4) if price and rent else None
        price_per_sqft = round(price / living_area, 2) if price and living_area else None
        grm = round(price / (rent * 12), 2) if price and rent else None

        # Compute bargain score
        score = 0
        if cap_rate and cap_rate >= cap_rate_threshold:
            score += 1
        if grm and grm <= grm_threshold:
            score += 1
        if price and tax_value and price < tax_value:
            score += 1
        is_bargain = score > 0

        row = {
            "zpid": home_info.get("zpid") or d.get("zpid"),
            "address": home_info.get("streetAddress") or d.get("addressStreet") or d.get("address"),
            "city": home_info.get("city") or d.get("addressCity"),
            "zip": home_info.get("zipcode") or d.get("addressZipcode"),
            "latitude": home_info.get("latitude") or d.get("latLong", {}).get("latitude"),
            "longitude": home_info.get("longitude") or d.get("latLong", {}).get("longitude"),
            "price": price,
            "rentZestimate": rent,
            "capRate": cap_rate,
            "GRM": grm,
            "pricePerSqFt": price_per_sqft,
            "beds": home_info.get("bedrooms") or d.get("beds") or 0,
            "baths": home_info.get("bathrooms") or d.get("baths") or 0,
            "livingArea": living_area,
            "lotArea": home_info.get("lotAreaValue") or 0,
            "lotAreaUnit": home_info.get("lotAreaUnit") or "",
            "homeType": home_info.get("homeType") or d.get("homeType") or "",
            "daysOnZillow": home_info.get("daysOnZillow") or 0,
            "homeStatus": home_info.get("homeStatus") or d.get("homeStatus") or "",
            "listingSubType": home_info.get("listing_sub_type") or {},
            #"priceChange": d.get("priceChange") or 0,
            "priceChange": price_change,
            "taxAssessedValue": tax_value,
            "isNonOwnerOccupied": home_info.get("isNonOwnerOccupied") or False,
            "isPreforeclosureAuction": home_info.get("isPreforeclosureAuction") or False,
            "isZillowOwned": home_info.get("isZillowOwned") or False,
            "isPremierBuilder": home_info.get("isPremierBuilder") or False,
            "has3DModel": d.get("has3DModel") or False,
            "hasVideo": d.get("hasVideo") or False,
            "url": d.get("detailUrl") or "",
            "bargainScore": score,
            "isPotentialBargain": is_bargain
        }

        rows.append(row)

    df = pd.DataFrame(rows)
    df = df[(df["homeType"] != "MANUFACTURED") & (df["homeType"] != "LOT")]
    df = df[df["price"] < 1000000]
    df.sort_values(by="bargainScore", ascending=False, inplace=True)
    df.to_csv(output_file, index=False, encoding="utf-8-sig")
    print(f"✅ Parsed {len(df)} listings into {output_file}, sorted by investment potential")

# --- MAIN ---
zip_city = {
    "zip":"94583", "city":"94583_sanramon",
    "zip":"94582", "city":"94582_sanramon",
    "zip":"94518", "city":"94518_concord", #central concord 37.47 crime rate
    "zip":"94521", "city":"94521_concord", #northeast  33.45
    "zip":"94520", "city":"94520_concord", #downtown 61.38
    "zip":"94513", "city":"94513_brentwood",
            }

if __name__ == "__main__":
    zip_code = "94513"
    max_items = 50

    # Scrape
    data = scrape_zillow_zip(zip_code=zip_code, max_items=max_items)

    # Parse
    if data:
        today_str = datetime.now().strftime("%Y-%m-%d")
        city_name = zip_city.get("city", "unknown").replace(" ", "_").lower()
        csv_file = f"zillow_{city_name}_investment_{today_str}.csv"
        parse_zillow_data_to_csv(data, csv_file)
