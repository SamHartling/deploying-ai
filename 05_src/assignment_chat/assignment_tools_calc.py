#assignment_tools_calc

#make a tool for calc_for_me

from math_tools import get_math_tool
from langchain_openai import ChatOpenAI
import os

def calc_for_me(user_message: str) -> str:
    """
    Returns calculations for the user without relying on the LLM itself to calculate the result.
    """
    get_math_tool(
    ChatOpenAI(
        model="gpt-4o",
        base_url='https://k7uffyg03f.execute-api.us-east-1.amazonaws.com/prod/openai/v1', 
        default_headers={"x-api-key": os.getenv('API_GATEWAY_KEY')})
    )

