"""
Common decorators for PERSONAL_OS: caching, timing, retry, async/sync bridging.
"""
import functools
import time
import asyncio
from typing import Callable, Any, TypeVar, ParamSpec
from threading import Lock
from collections import OrderedDict

P = ParamSpec("P")
R = TypeVar("R")


def timed(func: Callable[P, R]) -> Callable[P, R]:
    """Decorator to measure and print execution time."""
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            print(f"[TIMING] {func.__name__} took {elapsed:.3f}s")
    return wrapper


def cached(ttl_seconds: float = 300, maxsize: int = 128):
    """
    Time-based LRU cache decorator.
    
    Args:
        ttl_seconds: Time-to-live in seconds
        maxsize: Maximum number of cached entries
    """
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        cache: "OrderedDict[tuple, tuple[float, R]]" = OrderedDict()
        lock = Lock()
        
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            # Create cache key from args and kwargs
            key = (args, tuple(sorted(kwargs.items())))
            now = time.monotonic()
            
            with lock:
                # Check cache
                if key in cache:
                    timestamp, value = cache[key]
                    if now - timestamp < ttl_seconds:
                        # Move to end (LRU)
                        cache.move_to_end(key)
                        return value
                    else:
                        # Expired
                        del cache[key]
                
                # Call function
                result = func(*args, **kwargs)
                
                # Store in cache
                cache[key] = (now, result)
                
                # Evict oldest if over maxsize
                while len(cache) > maxsize:
                    cache.popitem(last=False)
                
                return result
        
        def clear_cache():
            with lock:
                cache.clear()
        
        wrapper.clear_cache = clear_cache  # type: ignore
        return wrapper
    
    return decorator


def retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (Exception,)
):
    """
    Retry decorator with exponential backoff.
    
    Args:
        max_attempts: Maximum number of attempts
        delay: Initial delay in seconds
        backoff: Multiplier for delay after each attempt
        exceptions: Exception types to catch and retry
    """
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            current_delay = delay
            last_exception = None
            
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_attempts - 1:
                        time.sleep(current_delay)
                        current_delay *= backoff
            
            raise last_exception
        
        return wrapper
    return decorator


def async_sync(func: Callable[P, R]) -> Callable[P, R]:
    """
    Decorator to run async function synchronously.
    Useful for calling async code from sync context (e.g., Qt slots).
    """
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        
        if loop and loop.is_running():
            # Already in async context, create task
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, func(*args, **kwargs))
                return future.result()
        else:
            # No running loop, run directly
            return asyncio.run(func(*args, **kwargs))
    
    return wrapper


def singleton(cls: type) -> type:
    """Singleton decorator for classes."""
    instances = {}
    
    @functools.wraps(cls)
    def wrapper(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]
    
    return wrapper  # type: ignore


def deprecated(reason: str = ""):
    """Decorator to mark functions as deprecated."""
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            import warnings
            msg = f"{func.__name__} is deprecated"
            if reason:
                msg += f": {reason}"
            warnings.warn(msg, DeprecationWarning, stacklevel=2)
            return func(*args, **kwargs)
        return wrapper
    return decorator