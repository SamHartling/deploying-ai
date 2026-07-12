#assignment_tools_badmusic

#make a tool for get_bad_music

from langchain.tools import tool

from utils.clients import get_client
import chromadb
from IPython.display import display, Markdown
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
import json
import os

client = get_client(use_gateway=True)
MODEL = os.getenv('MODEL')
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL')
COLLECTION_NAME = 'pitchfork_reviews'
CHROMA_URL = os.getenv('CHROMA_URL')

def get_context_data(query: str, collection: chromadb.Collection, top_n: int,
                     where_document: dict = None, where: dict = None):
    kwargs = dict(query_texts=[query], n_results=top_n)
    if where_document:
        kwargs['where_document'] = where_document
    if where:
        kwargs['where'] = where
    results = collection.query(**kwargs)
    context_data = []
    for idx in range(len(results['ids'][0])):
        details = dict(results['metadatas'][0][idx])
        details['text'] = results['documents'][0][idx]
        context_data.append(details)
    return context_data

def generate_prompt(query: str, context_data: list):
    top_n = len(context_data)
    prompt = f'Given a query, provide a detailed response using the context from relevant Pitchfork reviews. The context will contain references to {top_n} album reviews.\n\n'
    prompt += 'The score is numeric and its scale is from 0 to 10, with 10 being the highest rating. Any album with a score greater than 8.0 is considered a must-listen; album with a score greater than 6.5 is good.\n\n'
    prompt += f'<query>{query}</query>\n\n'
    prompt += '<context>\n'
    for k, context in enumerate(context_data):
        prompt += f'<album {k}>\n'
        prompt += f"- Album Title: {context.get('album', 'N/A')}\n"
        prompt += f"- Album Artist: {context.get('artist', 'N/A')}\n"
        prompt += f"- Album Score: {context.get('score', 'N/A')}\n"
        prompt += f"- Genre: {context.get('genre', 'N/A')}\n"
        prompt += f"- Label: {context.get('label', 'N/A')}\n"
        prompt += f"- Release Year: {context.get('year', 'N/A')}\n"
        prompt += f"- Review Quote: {context.get('text', 'N/A')}\n"
        prompt += f'</album {k}>\n\n'
    prompt += '</context>\n\n'
    prompt += '\nBased on the context and nothing else, provide a detailed response to the query.'
    return prompt

def generate_response(query: str, collection: chromadb.api.models.Collection, top_n: int = 3,
                      where_document: dict = None, where: dict = None):
    context_data = get_context_data(query, collection, top_n,
                                    where_document=where_document, where=where)
    prompt = generate_prompt(query, context_data)
    response = client.responses.create(
        model=MODEL,
        instructions='You are a helpful assistant that provides information based on Pitchfork reviews.',
        input=[{'role': 'user', 'content': prompt}],
        max_output_tokens=500,
        temperature=1.0
    )
    return response.output_text

USE_GATEWAY = os.getenv('USE_GATEWAY', 'False').lower() == 'true'

chroma = chromadb.HttpClient(host=CHROMA_URL)
if USE_GATEWAY:
    embedding_function = OpenAIEmbeddingFunction(
        api_key='any value',
        api_base='https://k7uffyg03f.execute-api.us-east-1.amazonaws.com/prod/openai/v1',
        api_type='openai',
        model_name=EMBEDDING_MODEL,
        default_headers={'x-api-key': os.getenv('API_GATEWAY_KEY')}
    )
else:
    embedding_function = OpenAIEmbeddingFunction(
        api_key=os.getenv('OPENAI_API_KEY'),
        model_name=EMBEDDING_MODEL
    )

collection = chroma.get_collection(
    name=COLLECTION_NAME,
    embedding_function=embedding_function
)

def keyword_search(query: str, collection: chromadb.api.models.Collection,
                   keyword: str, top_n: int = 3):
    """Vector search restricted to documents containing `keyword`."""
    return get_context_data(
        query, collection, top_n,
        where_document={'$contains': keyword}
    )

def metadata_search(query: str, collection: chromadb.api.models.Collection,
                    where_filter: dict, top_n: int = 3):
    """Vector search restricted to documents matching `where_filter` on metadata fields."""
    return get_context_data(query, collection, top_n, where=where_filter)

def llm_rerank(context_data: list, query: str, top_k: int = 3) -> list:
    """Re-rank context_data by relevance to query using a single LLM call."""
    if not context_data:
        return context_data

    # Build a compact candidate list for the model
    candidates_text = ''
    for i, c in enumerate(context_data):
        snippet = c.get('text', '')[:200].replace('\n', ' ')
        candidates_text += (
            f"[{i}] Artist: {c.get('artist', 'N/A')}, "
            f"Album: {c.get('album', 'N/A')}, "
            f"Score: {c.get('score', 'N/A')}, "
            f"Genre: {c.get('genre', 'N/A')}\n"
            f"    Excerpt: {snippet}\n\n"
        )

    rerank_prompt = (
        f'You are ranking album review candidates by how well they answer the user query.\n'
        f'Return ONLY a JSON array of candidate indices ordered from most to least relevant.\n'
        f'Example: [2, 0, 4, 1, 3]\n\n'
        f'Query: {query}\n\n'
        f'Candidates:\n{candidates_text}'
    )

    response = client.responses.create(
        model=MODEL,
        instructions='Return only a valid JSON array of integers. No explanation.',
        input=[{'role': 'user', 'content': rerank_prompt}],
        max_output_tokens=100,
        temperature=0.0
    )

    try:
        raw = response.output_text.strip()
        # Extract the JSON array even if the model wraps it in markdown
        start = raw.find('[')
        end = raw.rfind(']') + 1
        ranked_indices = json.loads(raw[start:end])
        # Filter valid indices and deduplicate
        valid = [i for i in ranked_indices if isinstance(i, int) and 0 <= i < len(context_data)]
        seen = set()
        deduped = [i for i in valid if not (i in seen or seen.add(i))]
        reranked = [context_data[i] for i in deduped]
        # Append any missing candidates at the end
        missing = [c for i, c in enumerate(context_data) if i not in seen]
        return (reranked + missing)[:top_k]
    except Exception:
        # Fallback: return original order
        return context_data[:top_k]


@tool
def get_bad_music(
    query: str,
    collection: chromadb.api.models.Collection,
    keyword: str = None,
    where_filter: dict = None,
    top_n_candidates: int = 5,
    top_k_final: int = 1
) -> list:
    """
    Hybrid retrieval pipeline:
      1. ChromaDB vector search with optional keyword + metadata filters
      2. LLM re-ranking to top_k_final
    Returns a list of context_data dicts.
    """
    where_document = {'$contains': keyword} if keyword else None
    candidates = get_context_data(
        query, collection, top_n_candidates,
        where_document=where_document,
        where=where_filter
    )
    if not candidates:
        print('Warning: no candidates returned for the given filters.')
        return []
    return llm_rerank(candidates, query, top_k=top_k_final)