#tools_facts

#make a tool for get_useless_facts
from langchain.tools import tool
import json
import requests

@tool
def get_useless_facts(n:int=1) -> str:
    """
    Returns n random facts from the uselessfacts API.
    """
    url = "https://uselessfacts.jsph.pl/api/v2/facts/random"
    params = {
        "count": n
    }
    response = requests.get(url, params=params)
    resp_dict = json.loads(response.text)
    facts_list = resp_dict.get("data", [])
    facts = "\n".join([f"{i+1}. {fact}\n" for i, fact in enumerate(facts_list)])
    return facts

