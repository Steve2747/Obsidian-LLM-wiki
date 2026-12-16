---
title: "28 llama.cpp Flags You Should Know"
source: "https://www.youtube.com/watch?v=eItrjzseZdo&list=PLG3nsLXx7imI&index=2"
author:
  - "[[Dainamo]]"
published: 2026-08-30
created: 2026-12-04
description: "If you use llama.cpp, the number of launch flags can get confusing fast.In this video, I break down 28 useful llama.cpp flags, explain what they actually do, and show how they fit together in a prac"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=eItrjzseZdo)

If you use llama.cpp, the number of launch flags can get confusing fast.  
  
In this video, I break down 28 useful llama.cpp flags, explain what they actually do, and show how they fit together in a practical llama-server command.  
  
We cover model loading, GPU offloading, context size, batching, CPU threads, KV cache settings, server configuration, sampling controls, LoRAs, multimodal models, and multi-GPU setups.  
  
llama.cpp changes quickly, so defaults and available options may change between versions. Always check the help output for your current build:  
  
llama-server --help  
  
Some of the flags covered include:  
  
\-m • -ngl • -c • -b • -ub • --flash-attn • -t • -tb • -ctk • -ctv • -np • --host • --port • --api-key • --temp • --top-p • --min-p • --repeat-penalty • --seed • --top-k • --mlock • --no-mmap • --lora • --mmproj • --split-mode • --tensor-split • --main-gpu  
  
Printable version: https://github.com/DainamoLabs/TechnicalDocs/blob/main/llama\_cheatsheet.pdf  
  
Chapters  
  
0:00 - Intro  
2:10 - CPU Usage  
4:12 - Network Options  
6:00 - Sampling  
9:33 - Advanced Options  
11:39 - Multi GPU  
13:10 - Outro  
  
#llamacpp #localai #llm #opensourceai #ai

## Transcript

### Intro

**0:00** · If you use llama.cpp, there are a lot of launch flags that can look pretty cryptic at first. So, in this video, I am going to go through some of the most useful ones, explain what they actually do, and build up a practical llama server command along the way. Keep in mind that llama.cpp changes pretty quickly, so some defaults and options can change between versions. Starting with llama server, this launches llama.cpp as a local HTTP server, giving you a web interface as well as an OpenAI compatible API that other applications can connect to. Next is {dash}m, short for model.

**0:32** · This simply tells llama.cpp which GGUF model file you want to load.

**0:37** · So, here, model.gguf would be replaced with the actual path to your model. {dash}ngl controls how many layers of the model are offloaded to your GPU. A very high value, like 999, effectively tells llama.cpp to put every possible layer on the GPU. If you don't have enough VRAM, you can lower this and leave some of the model on the CPU. Newer versions of llama.cpp also support values like all, but you'll still see 999 used pretty commonly.

**1:04** · {dash}c controls the context size. In this example, we're giving the model a context window of 32,768 tokens.

**1:13** · Increasing this lets the model work with longer conversations or documents, but it also increases memory usage, primarily through the KV cache. More on that later. {dash}b is the logical maximum batch size. In simple terms, this determines how many tokens llama.cpp can group together while processing a prompt. Larger values can improve prompt processing throughput, although the best setting will depend on your hardware. {dash}ub, or micro batch size, controls how much of that batch is physically processed at once.

**1:40** · So, while {dash}b might be 2048 tokens, llama.cpp can break that into smaller physical chunks of 512 tokens. This is useful for balancing performance against memory usage. {dash}{dash}flash\_attn forces flash attention to be enabled. On supported hardware, flash attention can make attention calculations more efficient and can also reduce memory usage, especially at larger context sizes. The exact performance improvement will depend on your model, back end, and GPU. Those are some of the core options.

### CPU Usage

**2:12** · Now, let's add a few settings for CPU usage and memory. {dash}t or threads controls how many CPU threads llama.cpp uses during token generation. So, with {dash}t6, llama.cpp is allowed to use six CPU threads while it is generating tokens one by one. That doesn't necessarily mean six physical CPU cores, it means six CPU execution threads as exposed by your operating system. And more threads doesn't automatically mean better performance.

**2:36** · Depending on your CPU memory bandwidth and how much work is already being handled by the GPU, increasing this too far can actually hurt performance. So, this is one of those settings that is worth benchmarking on your specific system.

**2:49** · {dash}tb controls the number of CPU threads used during prompt and batch processing. So, with {dash}tb 12, llama.cpp can use up to 12 CPU threads while it is processing the initial prompt or larger batches of tokens. This is separate from {dash}t, which means you could use six threads during normal token generation, but 12 threads when processing the prompt. Prompt processing tends to be much more parallel than generating one token at a time. So, it can often make sense to give the batch processing stage more CPU threads.

**3:19** · {dash}ctk controls the data type used for the key portion of the KV cache. In this example, q8\_0 tells llama.cpp to store those key values in an 8-bit quantized format instead of a higher precision format like floating point 16.

**3:34** · That reduces the amount of memory used by the KV cache, which can be especially helpful when you are running long context windows. The trade-off is that you are reducing precision slightly. So, this is mainly a memory optimization.

**3:46** · {dash}ctv does the same thing, but for the value portion of the KV cache. So, with dash-ctv-q8\_0, the value cache is also stored using 8-bit quantization. If you use q8\_0 for both the key and value cache, you can significantly reduce KV cache memory usage compared with higher precision formats. That can be useful if you are trying to fit a larger context window into limited VRAM or system memory.

**4:11** · Dash-np or parallel controls how many server slots Llama server creates. With dash-np4, the server has four slots available for handling work concurrently. That means Llama server can manage multiple requests at the same time instead of relying on a single slot. This is most useful when multiple applications or users are connecting to the same server.

### Network Options

**4:31** · The tradeoff is that more parallel slots can increase memory usage and divide available compute between requests.

**4:37** · Dash-dash-host controls which network interface Llama server listens on. When it is bound only to localhost, the server can normally only be reached from the same computer. Setting the host to the one shown above tells Llama server to listen on all available network interfaces. That means another device on your local network could connect to the server assuming your firewall and network settings allow it. It does not automatically mean the server is exposed to the public internet, but it does make the server reachable beyond just localhost. Dash-dash-port controls which network port Llama server listens on.

**5:07** · In this example, we're using port 8080. So, if Llama server is running on your own computer, you would normally connect to it through something like localhost 8080. If you change this to port 5000, for example, you would instead connect through localhost 5000. The port doesn't change how the model runs. It simply determines where clients connect to the server. Dash-dash-api-key enables API key authentication for Llama server.

**5:32** · Here, your key would be replaced with whatever secret key you want clients to use. Once this is enabled, a client has to provide that key when making requests to the server. If you are only running Llama server locally on your own machine, you may not need API key authentication, but it becomes much more important when you allow other devices to access the server, like we did earlier with {dash}{dash} host 0.0.0.0.

**5:54** · And if you're exposing llama server outside of a trusted local network, an API key shouldn't be your only layer of security. So far, we've mostly been controlling how llama.cpp loads and runs the model. Now, let's look at a few sampling options, which actually influence how the model chooses its responses. {dash}{dash} temp, or temperature, controls how much randomness is introduced when the model chooses its next token. Here, we've set the temperature to 0.8. Lowering that value generally makes the model more predictable and more likely to choose high probability tokens.

### Sampling

**6:23** · Increasing it gives lower probability tokens more of a chance, which can make responses more varied or creative, but potentially also less consistent. Temperature works alongside the other sampling settings we're about to cover, rather than completely determining the output on its own. {dash}{dash} top\_p is another way of controlling which tokens the model is allowed to sample from. With a top\_p of 0.95, llama.cpp considers the most likely tokens until their combined probability reaches 95% and filters out the rest.

**6:52** · So, instead of always considering the entire vocabulary, sampling is concentrated on a smaller group of relatively plausible choices.

**7:00** · Lowering top\_p makes that group more restrictive, while increasing it allows more possible tokens into the sampling pool. Top\_p doesn't limit the model to a fixed number of candidates. Instead, it keeps the most likely tokens until their combined probability reaches the specified threshold. {dash}{dash} min\_p also filters unlikely tokens, but it works relative to whatever token the model currently considers most probable.

**7:23** · With a value of 0.05, a token generally needs to have a probability of at least 5% of the probability of the best token to remain eligible. So, if the strongest token is extremely likely, min\_p becomes more selective. If the model is less certain, more alternatives can remain available.

**7:40** · That adaptive behavior is what makes min\_p different from simply choosing a fixed number of candidates. Min p works relative to the probability of the model's best token. A higher min p is more selective, while a lower min p allows more lower probability alternatives to remain in play. --repeat penalty discourages the model from repeatedly selecting tokens that it has recently used. Here we're using a value of 1.1, which applies a relatively mild repetition penalty. A value of 1.0 effectively means no repetition penalty, and increasing the value makes previously used tokens less attractive.

**8:13** · This can help reduce repetitive sentences or loops, although setting it too aggressively can also make otherwise natural repetition less likely. With no repetition penalty, the model is more willing to reuse the same words and phrasing. Increasing the penalty encourages more varied wording. --seed controls the random seed used during sampling. Here we're using the number 42, but there's nothing special about that particular number. You could use another fixed integer. Using a fixed seed can make repeated tests more reproducible, which is particularly useful when benchmarking different llama.cpp settings.

**8:44** · Just keep in mind that a matching seed doesn't necessarily guarantee identical output across every llama.cpp version, back end, or hardware configuration. The seed controls the random starting point used during sampling. Changing it can lead to different outputs, even when the prompt and the rest of the settings stay the same. --top k limits sampling to a fixed number of the model's most probable next tokens. With a top k of 40, llama.cpp keeps only the 40 highest probability token candidates and filters out everything below them.

**9:14** · So, while top p works using cumulative probability, top k simply places a hard limit on the number of candidates. In practice, top k, top p, min p, and temperature can all interact as part of the model's overall sampling strategy. With a lower top k value, the model samples from a smaller fixed set of likely next token candidates.

### Advanced Options

**9:33** · Raising top k allows a broader set of candidates, which can increase variation. Now, I'll collapse the options we've already covered and move into some more advanced controls for sampling model loading, adapters, and multi-modal models. {dash} {dash} mlock tells llama.cpp to try to lock model data into physical RAM. Normally, the operating system can move less active memory into swap when it needs RAM for something else. Using mlock helps prevent the model's memory from being swapped out to disk, which can avoid a major performance hit if the system comes under memory pressure.

**10:02** · The obvious trade-off is that you're telling the operating system that this memory should remain resident. So, you want to make sure you actually have enough RAM available. In newer llama.cpp versions, you may also see this behavior configured through the newer {dash} {dash} load mode option. {dash} {dash} no mmap disables memory mapped model loading. By default, llama.cpp can memory map GGUF files, which allows the operating system to map portions of that file into the process without immediately copying the entire model into conventional allocated memory.

**10:30** · Using {dash} {dash} no mmap instead loads the model through normal memory allocation. This can be useful in certain environments or when troubleshooting memory mapping behavior, but mmap is generally a useful default, so this isn't a flag everyone needs.

**10:43** · Like {dash} {dash} mlock, newer llama.cpp versions are moving some of these loading controls under {dash} {dash} load mode. {dash} {dash} lora loads a lora adapter and applies it on top of the base model. In this example, adapter.gguf would be replaced with the path to the lora you actually want to use. A lora contains a relatively small set of learned changes, rather than an entirely separate copy of the base model.

**11:03** · That lets you modify things like the model's behavior, style, or specialization, while continuing to use the original base model underneath. {dash} {dash} mmproj specifies the multi-modal projector used by compatible multi-modal models. For example, a vision language model needs a way to translate information from an image encoder into representations that the language model can actually understand. That projector is often distributed as a separate GGUF file, and {dash} {dash} mmproj tells llama.cpp where to find it.

**11:31** · So, if you are running a text-only model, you normally won't need this option. But, for compatible vision or multimodal models, it can be an essential part of loading the model correctly. Finally, let's look at three options that become particularly useful if you are running llama.cpp across multiple GPUs. {dash}sm or split mode controls how llama.cpp distributes model data when multiple GPUs are available. With {dash}sm layer, complete model layers are distributed between the GPUs.

### Multi GPU

**11:58** · So, instead of every GPU holding the exact same model, different portions of the model can live on different devices. This is especially useful when a model is too large to fit into the VRAM of a single GPU. {dash}ts or tensor split controls the relative amount of model data assigned to each GPU. Here we have two GPUs and a split of 1,1, which gives both GPUs equal weight. In other words, llama.cpp will aim for roughly an even split. These numbers are ratios rather than percentages.

**12:25** · So, 3,1, for example, would tell llama.cpp to give the first GPU roughly three times as much of the split as the second. That is useful if your GPUs have different amounts of VRAM. For example, if GPU 1 has 32 GB of VRAM and GPU 2 has 16 GB of VRAM, you might allocate twice as many layers to GPU 1 using a split such as 2,1. {dash}mg or main GPU selects which GPU llama.cpp treats as the main device for operations whose placement depends on the selected split mode. With {dash}mg0, we're selecting GPU 0.

**12:56** · The important detail is that the exact role of the main GPU changes depending on the split mode you are using. So, this doesn't simply mean that GPU 0 contains most of the model.

**13:06** · In a multi-GPU configuration, think of it as choosing the primary device for the parts of the workload that aren't distributed in the same way as the model split. And with that, we've covered 28 of the llama.cpp options I think are most useful to actually understand. You definitely don't need all of these in every command. Some control model loading, some affect performance and memory usage, others control the server or sampling behavior, and a few only become relevant for things like multimodal models or multiple GPUs. The goal isn't to memorize every flag. It is to know what options are available when you actually need to tune something.

### Outro

**13:33** · If there is a llama.cpp flag I missed that you think belongs on the cheat sheet, leave it in the comments.