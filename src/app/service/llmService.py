from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate, MessagePlaceholder
from langchain_core.pydantic_v1 import BaseModel,Field
from langchain_groq import ChatGroq
from service.Expense import Expense

class LLMService:
  def __init__(self):
    load_dotenv()
    self.prompt = ChatPromptTemplate.from_messages([
        ("system", 
         "You are an expert extraction algorithm."
         "Only extract relevant information from the text."
         "If you do not know the value of an attribute asked to extract, return null for the attribute's value"),
        ("human", "{text}")
    ])
    self.apiKey = os.getenv("GROQ_API_KEY")
    self.llm = ChatGroq(api_key=self.apiKey, model="gpt-4o-mini", temperature=0.0)

    self.runnable = self.prompt | self.llm.with_structured_output(schema = Expense)

  def runLLM(self, message):
    return self.runnable.invoke({"text": message})