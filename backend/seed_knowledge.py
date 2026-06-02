import os
from dotenv import load_dotenv
from supabase import create_client
from sentence_transformers import SentenceTransformer

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

sb = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

# Initialize the free, local embedding model
print("Loading embedding model (this takes a few seconds)...")
model = SentenceTransformer('all-MiniLM-L6-v2')

ADTECH_DOCS = [
    {
        "title": "Prebid.js Price Granularity Guide",
        "content": "Price granularity in Prebid.js controls how bid prices are translated into targeting key-values. Options: low (0.50 increments up to $5), medium (0.10 increments up to $20), high (0.01 increments up to $20), auto (sliding scale), dense (0.01 up to $3, then 0.05), custom (define your own). For maximum revenue use dense or custom granularity. Configure with: pbjs.setConfig({ priceGranularity: 'dense' }); Custom example: pbjs.setConfig({ priceGranularity: { buckets: [{ precision: 2, min: 0, max: 3, increment: 0.01 }] }});",
        "doc_type": "guide",
        "tags": ["prebid", "price granularity", "configuration"]
    },
    {
        "title": "GAM Line Item Types Explained",
        "content": "Google Ad Manager line item types and priority order (highest to lowest): 1. Sponsorship (priority 4) - guaranteed, share of voice. 2. Standard (priority 8) - guaranteed impressions. 3. Network (priority 12) - non-guaranteed, fills remnant. 4. Bulk (priority 12) - non-guaranteed, large volume. 5. Price Priority (priority 16) - highest CPM wins. 6. House (priority 16) - lowest priority, own ads. For header bidding use Price Priority line items with key-value targeting hb_pb.",
        "doc_type": "guide",
        "tags": ["gam", "line items", "priority"]
    },
    {
        "title": "ads.txt Troubleshooting Guide",
        "content": "ads.txt issues and fixes: 1. File not found: Place ads.txt at root domain, not subdomain. 2. Unauthorized seller: Add missing SSP/exchange entries. 3. Format errors: Each line must be domain,publisherID,relationship,certID. 4. Relationship types: DIRECT (you have direct contract) or RESELLER (sold through intermediary). 5. Check with: Google Search Console, adstxt.com validator. 6. Common mistake: Using subdomain instead of root domain. 7. App-ads.txt: For mobile apps, host on developer website.",
        "doc_type": "troubleshoot",
        "tags": ["ads.txt", "troubleshooting", "authorization"]
    },
    {
        "title": "Header Bidding vs Waterfall Comparison",
        "content": "Header Bidding advantages over Waterfall: All SSPs bid simultaneously (vs sequential in waterfall), Higher CPMs due to real competition (typically 20-40% revenue lift), Better inventory utilization, More transparency in auction. Waterfall disadvantages: First SSP gets priority regardless of bid price, Revenue loss from suboptimal allocation, Latency from sequential calls. When to use waterfall: Direct deals, guaranteed campaigns. When to use header bidding: Open auction, remnant inventory. Recommended: Hybrid approach - direct deals in GAM + header bidding for remnant.",
        "doc_type": "guide",
        "tags": ["header bidding", "waterfall", "comparison", "revenue"]
    },
    {
        "title": "CPM Drop Root Causes and Fixes",
        "content": "Common causes of CPM drops: 1. Seasonal (Q1 lowest, Q4 highest) - normal pattern. 2. Floor price too high - reducing fill rate. 3. SSP/exchange issues - check SSP dashboards for anomalies. 4. Viewability drop - advertisers paying less for low viewability. 5. Ad unit changes - size, placement, lazy loading affecting performance. 6. Prebid timeout too low - bidders not responding in time. 7. Loss of key demand partner - check individual SSP CPMs. 8. Invalid traffic increase - check IVT reports. Diagnostic steps: Compare CPM by SSP, by ad unit, by geography, by device. Fix priority: Check SSP status first, then floor prices, then technical issues.",
        "doc_type": "troubleshoot",
        "tags": ["cpm", "revenue", "troubleshooting", "optimization"]
    },
    {
        "title": "Prebid.js Debugging Guide",
        "content": "Prebid.js debugging commands in browser console: 1. pbjs.getBidResponses() - see all bids returned. 2. pbjs.getAllWinningBids() - see which bids won. 3. pbjs.getAdserverTargeting() - see key-values sent to GAM. 4. pbjs.getBidderStatus() - check which bidders responded. 5. pbjs.getConfig() - view current configuration. Enable debug mode: pbjs.setConfig({ debug: true }); Common issues: No bids: Check bidder params, floor prices, ad unit sizes. Bids not winning: Check GAM line item setup, key-value targeting. Timeout issues: Increase pbjs.setConfig({ bidderTimeout: 3000 }); Currency issues: Enable currency module with correct rates.",
        "doc_type": "troubleshoot",
        "tags": ["prebid", "debugging", "troubleshooting"]
    },
    {
        "title": "Presales vs. Ad Trafficking Workflows",
        "content": "STRICT SEPARATION PROTOCOL: Presales and Ad Trafficking workflows must never be merged. Presales Workflow: Focuses on media planning, inventory forecasting, RFP responses, and proposal generation prior to IO signature. Operations are strategic. Ad Trafficking Workflow: Begins strictly post-sale. Focuses on physical GAM setup, creative QA, assigning line items, implementing targeting parameters, generating third-party tags, and daily pacing/optimization. When auditing presentations or processes, maintain absolute isolation between these two domains.",
        "doc_type": "guide",
        "tags": ["workflow", "presales", "ad trafficking", "process"]
    },
    {
        "title": "Video Ad Optimization & Troubleshooting",
        "content": "Optimizing video demand requires distinct monitoring. Common formats: Instream (pre/mid/post-roll) and Outstream (in-article). VAST/VPAID Errors: VAST 303 (Empty VAST response) indicates no fill; adjust floor prices or add demand. VAST 400 (General Linear error) indicates formatting issues. VAST 901 (General VPAID error) usually points to wrapper timeouts or player incompatibilities. Optimization steps: Ensure player dimensions meet demand minimums (e.g., 400x300 for premium SSPs), monitor daily revenue metrics on dedicated dashboards, and separate CTV/OTT reporting from standard web video.",
        "doc_type": "troubleshoot",
        "tags": ["video", "vast", "vpaid", "optimization"]
    }
]

def seed():
    saved = 0
    print("\nGenerating vector embeddings and pushing to Supabase...")
    for doc in ADTECH_DOCS:
        try:
            # Generate the vector embedding for the content
            embedding = model.encode(doc['content']).tolist()
            
            # Attach the embedding to the document payload
            payload = {
                "title": doc["title"],
                "content": doc["content"],
                "doc_type": doc["doc_type"],
                "tags": doc["tags"],
                "embedding": embedding  # This must match your Supabase pgvector column name
            }
            
            sb.table("knowledge_docs").insert(payload).execute()
            saved += 1
            print(f"✅ Added & Embedded: {doc['title']}")
        except Exception as e:
            print(f"⚠️ Failed to add '{doc['title']}': {e}")
            
    print(f"\nDone. Successfully embedded and added {saved} documents to the knowledge base.")

if __name__ == "__main__":
    seed()