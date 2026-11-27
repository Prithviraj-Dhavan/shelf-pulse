"""Thread-safe global token-bucket rate limiter with Retry-After pause support."""
import time
import threading
import random

class RateLimiter:
    """Thread-safe token-bucket rate limiter ensuring global request budget."""
    def __init__(self, target_rate: float = 8.5, burst_capacity: float = 8.5):
        self.rate = target_rate
        self.capacity = burst_capacity
        self.tokens = burst_capacity
        self.last_update = time.monotonic()
        self.lock = threading.Lock()
        self.pause_until = 0.0

    def pause(self, seconds: float):
        """Globally pause all workers (e.g. on 429 Retry-After)."""
        with self.lock:
            now = time.monotonic()
            target_pause = now + seconds + random.uniform(0.1, 0.4)
            if target_pause > self.pause_until:
                self.pause_until = target_pause
                self.tokens = 0.0  # Reset tokens after pause

    def acquire(self):
        """Acquire a token, blocking if rate limit is reached or paused."""
        while True:
            with self.lock:
                now = time.monotonic()
                # Check global pause
                if now < self.pause_until:
                    sleep_time = self.pause_until - now
                else:
                    # Refill tokens
                    elapsed = now - self.last_update
                    self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                    self.last_update = now

                    if self.tokens >= 1.0:
                        self.tokens -= 1.0
                        return
                    else:
                        sleep_time = (1.0 - self.tokens) / self.rate

            # Sleep outside lock
            time.sleep(max(0.01, min(sleep_time, 0.5)))
