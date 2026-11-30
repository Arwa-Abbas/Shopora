
from dotenv import load_dotenv
load_dotenv()

from langfuse import get_client

client = get_client()

print("Auth check:", client.auth_check())

with client.start_as_current_observation(
    as_type="span",
    name="shopora-manual-test",
) as span:
    span.update(output="Manual trace test succeeded")

client.flush()

print("Trace flushed.")
