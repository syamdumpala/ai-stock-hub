import redis

r = redis.Redis.from_url('redis://localhost:6379/0', decode_responses=True)
print('PING', r.ping())
print('GET heartbeat', r.get('stockhub:worker:heartbeat'))
print('KEYS', r.keys('stockhub:*'))
