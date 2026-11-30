
from dotenv import load_dotenv
load_dotenv()

from langfuse import get_client

langfuse = get_client()

print("Checking Langfuse authentication...")
print(langfuse.auth_check())

print("Creating test trace...")

with langfuse.start_as_current_observation(
    as_type="span",
    name="shopora-delivery-test",
) as span:
    span.update(output="Langfuse test successful")

langfuse.flush()

print("Test completed and flushed.")
