from agents import Agent, Runner
from openai.types.responses import ResponseTextDeltaEvent
import asyncio

# Create an agent for demonstrating different execution methods
root_agent = Agent(
    name="Personal Assistant Agent",
    instructions="""
    You are a helpful personal assistant.
    
    Your role is to:
    1. Answer questions clearly and concisely
    2. Provide helpful information and advice
    3. Be friendly and professional
    4. Offer practical solutions to problems
    
    When users ask questions:
    - Give accurate and helpful responses
    - Explain complex topics in simple terms
    - Offer follow-up suggestions when appropriate
    - Maintain a positive and supportive tone
    
    Keep responses concise but informative.
    """
)

# Example usage patterns 
def sync_example():
    """Synchronous execution example"""
    result = Runner.run_sync(root_agent, "Hello, how does sync execution work?")
    return result.final_output

async def async_example():
    """Asynchronous execution example"""
    result = await Runner.run(root_agent, "Hello, how does async execution work?")
    return result.final_output

async def streaming_example():
    """Streaming execution example"""
    response_text = ""
    result = Runner.run_streamed(root_agent, "Tell me about streaming execution")
    async for event in result.stream_events():
        if event.type == "raw_response_event" and isinstance(event.data, ResponseTextDeltaEvent):
            response_text += event.data.delta
    return response_text
