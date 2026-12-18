# GGUF Pair

**[Try GGUF Pair in your browser](https://huggingface.co/spaces/jacklarmer/gguf-pair).** No Python install or sign-in needed. The Space checks files locally and includes a built-in example.

A small offline command-line tool to check whether a llama.cpp text GGUF and a multimedia projector (`mmproj`) advertise different embedding widths. Use it when a folder contains several projectors, or before loading a large model with a projector you are not sure about.

**Run with Python 3.8+**. No extra packages, network, GPU, or llama.cpp installation needed. Download `gguf_pair.py` or clone this repository.

```bash
python3 gguf_pair.py ./model.gguf --projector ./mmproj.gguf
python3 gguf_pair.py ./model.gguf --scan ./downloads --json
```

On Windows, use `py -3` if `python3` is not available.

- **Width mismatch:** These files advertise different widths. Use the projector published for your exact model instead.
- **Width agrees:** The advertised widths match. This is not proof of compatibility; use the publisher's matching projector.
- **Unknown:** One of the files omits a needed metadata field or uses unsupported metadata. Check the model card; the tool does not guess by filename.

The folder scan is nonrecursive. Vision and audio dimensions are listed separately when present. Exit codes: **0** width agrees for the selected projector (or at least one in a scan), **1** a mismatch for the selected projector (or every candidate in a scan), **2** unknown, unreadable, invalid input, or no candidates. Only GGUF v2/v3 metadata is inspected. This does not load tensors, validate model integrity, check architecture-specific mappings or special tokens, or guarantee that a runtime supports the pair.

## Worked example

Using public Q8_0 metadata from [SmolVLM-256M-Instruct-GGUF](https://huggingface.co/ggml-org/SmolVLM-256M-Instruct-GGUF/tree/b9e4379657e1450d04d02eec8e345667265b0a00) and [SmolVLM-500M-Instruct-GGUF](https://huggingface.co/ggml-org/SmolVLM-500M-Instruct-GGUF/tree/72e986006ef53e37cdd3f6d4241c90b0f01df376), selecting the 256M text model gives:

```text
'SmolVLM-256M-Instruct-Q8_0.gguf': text width 576
'mmproj-SmolVLM-256M-Instruct-Q8_0.gguf': width agrees (vision=576)
'mmproj-SmolVLM-500M-Instruct-Q8_0.gguf': width mismatch (vision=960)
Equal advertised widths do not prove compatibility; use the publisher's matching projector.
```

No model files are included. See the [GGUF format specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md) and [llama.cpp multimodal setup](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md).
