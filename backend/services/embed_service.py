import os
from supabase import create_client

def get_supabase():
    return create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY")
    )

def get_embedding(text: str) -> list:
    from groq import Groq
    # Use Groq to generate a search query, then do keyword search
    # (Free alternative to OpenAI embeddings)
    return None

def search_knowledge_base(query: str, limit: int = 3) -> list:
    sb = get_supabase()
    try:
        # Search by keywords in title and content
        words = query.lower().split()
        adtech_words = [w for w in words if len(w) > 3][:5]

        results = []
        for word in adtech_words:
            res = sb.table("knowledge_docs")\
                .select("id, title, content, doc_type, tags")\
                .ilike("content", f"%{word}%")\
                .limit(3)\
                .execute()
            results.extend(res.data)

        # Also search news
        news_results = []
        for word in adtech_words[:3]:
            res = sb.table("adtech_news")\
                .select("id, title, summary, url, source")\
                .ilike("title", f"%{word}%")\
                .limit(3)\
                .execute()
            news_results.extend(res.data)

        # Deduplicate
        seen = set()
        unique_docs = []
        for doc in results:
            if doc['id'] not in seen:
                seen.add(doc['id'])
                unique_docs.append({
                    "title": doc['title'],
                    "content": doc['content'][:500],
                    "type": doc.get('doc_type', 'document'),
                    "source": "Knowledge Base"
                })

        unique_news = []
        seen_news = set()
        for item in news_results:
            if item['id'] not in seen_news:
                seen_news.add(item['id'])
                unique_news.append({
                    "title": item['title'],
                    "content": item.get('summary', '')[:300],
                    "type": "news",
                    "source": item.get('source', 'News'),
                    "url": item.get('url', '')
                })

        return unique_docs[:2] + unique_news[:3]
    except Exception as e:
        print(f"Knowledge search error: {e}")
        return []

def add_to_knowledge_base(title: str, content: str, doc_type: str, tags: list = []):
    sb = get_supabase()
    try:
        sb.table("knowledge_docs").insert({
            "title": title,
            "content": content,
            "doc_type": doc_type,
            "tags": tags
        }).execute()
        return True
    except Exception as e:
        print(f"Error adding to knowledge base: {e}")
        return False