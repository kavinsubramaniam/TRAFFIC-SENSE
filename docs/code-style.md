# Comment and docstring style

Every module, class and function in TrafficSense is documented with the same template, so any file reads the same way. Python uses docstrings. TypeScript and C++ use the same sections inside `/** ... */` blocks.

## The template

### Module (top of every file)

```python
"""
MODULE: forward_request.py

Purpose:
    What does this file handle, and where does it sit in the system?

Responsibilities:
    - One line per job the file does, naming the function or class that does
      it (get_service_url).
"""
```

### Class

```python
class InferenceService:
    """
    Purpose:
        What responsibility does this class handle?

    Attributes:
        job_service:
            What information does it store?

    Main operations:
        - create_video_job(): what operations can this class perform?

    Lifecycle:
        How is it created, used and cleaned up? (for example: created once by
        get_inference_service() and shared until the process stops)
    """
```

- Classes that only hold data (SQLAlchemy models, Pydantic schemas, dataclasses, TS types) write `None: it only holds data.` under Main operations.
- Lifecycle says who creates the object, how long it lives and what releases it, such as per request, once per process, or one per video.

### Function

```python
def get_service_url(service_name: str, service_port: str) -> str:
    """
    Purpose:
        What does this function do?

    Inputs:
        service_name:
            What information does it receive?

    Process:
        1. What happens first?
        2. What happens next?
        3. How is the task completed?

    Output:
        What does the function return?

        Errors:
            Which exceptions it raises, and when.

    Why:
        Why is this function needed? Only when it adds useful context.
    """
```

- **Inputs** lists every parameter, or `None.` when there are none (`self` and `cls` are left out).
- **Process** has short numbered steps. A trivial function has one step. When the body is split into steps, it carries matching `# 1.`, `# 2.` comments.
- **Output** is `None.` when nothing is returned. Raised errors go under a nested `Errors:` label.
- **Why** is optional. Use it for decisions shaped by the architecture, such as the gateway trusting headers, the private network, Kafka delivery rules or constant-time login.
- A blank line separates each section.

### Tests

- Test modules get the MODULE header.
- Fixtures, fakes and helpers get the full template.
- `test_*` functions keep a **one-line docstring** saying what they check, for example `"""A cross-site PUT is refused with 403."""`. Their names and asserts already show the steps.

## TypeScript / React

The same sections inside `/** */`. A React component's props are its Inputs, and `Props`/data types use the class sections.

```tsx
/**
 * Purpose:
 *     Upload a video for processing, straight to the inference service.
 *
 * Inputs:
 *     file:
 *         The video file.
 *     frameStride:
 *         Run the detector on every Nth frame (1-30).
 *
 * Process:
 *     1. Put the file in a FormData body.
 *     2. POST it to the inference service (not the gateway), with the cookie.
 *
 * Output:
 *     The queued job; poll fetchInferenceJobs() for its progress.
 *
 * Why:
 *     Large files never pass through the gateway.
 */
```

## C++

The same sections inside `/** */` (see `yolo_parser.cpp`). Structs use the class sections.

## Inline comments

1. **Explain *why*, not *what*.** `# strip client identity headers` repeats the code, while `# a client could otherwise claim to be admin` explains it.
2. **Constants say what they mean and their unit:** `TIMEOUT_SECONDS = 3600  # one pipeline run`.
3. **No banner lines (`# =====`)** and no section headers for imports.

## Shell, YAML and config files

Start with a `#` header block saying what the file is for and who reads it. After that, put a comment above each setting that isn't obvious. [configuration.md](configuration.md) explains each file field by field.
