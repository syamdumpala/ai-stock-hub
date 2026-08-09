import time
from datetime import datetime, timezone
import redis

r = redis.Redis.from_url('redis://localhost:6379/0', decode_responses=True)
print('Starting heartbeat emitter')
try:
    while True:
        now = datetime.now(timezone.utc).isoformat()
        r.set('stockhub:worker:heartbeat', now, ex=30)
        print('heartbeat set', now)
        time.sleep(5)
except KeyboardInterrupt:
    print('stopping')
