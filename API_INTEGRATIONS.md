# API integrations

Everything here is optional. The app works without any account, but then it has no AI, no online search and no upload.

## 1. AI model

Open **AI providers**, add a provider and press **Test connection**.

**Ollama (free, local).** Install it from https://ollama.com, then:

```powershell
ollama pull qwen3:8b
```

Add a provider of type Ollama with the model `qwen3:8b`. With 8 GB of video memory, stay at 7B to 8B models in 4-bit. The app runs one model call at a time and unloads the model after two minutes. Small models make more mistakes in long scripts and fact-checks. The app rejects invented quotes, but read the results.

**Anthropic Claude (paid).** Create a key at https://platform.claude.com. The default model is `claude-opus-5-6`, which needs 30-day data retention on your account. For lower cost, enter `claude-sonnet-5-6` or `claude-haiku-5-5`. If Claude declines a request, Anthropic may answer with a fallback Claude model.

**Other services (paid or local).** Choose "OpenAI-compatible" for OpenAI, OpenRouter, Groq or LM Studio. Enter the prices per million tokens, or spending limits cannot count these calls.

Default limits are $2 a day and $20 a month. Change them under **AI providers > Limits and models**.

## 2. YouTube

You need your own Google Cloud OAuth client:

1. Open https://console.cloud.google.com and create a project.
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Set up the OAuth consent screen and add your own Google account as a test user.
4. Create an OAuth client of type **Web application** with this redirect address:
   `http://127.0.0.1:8000/api/publishing/oauth/callback`
5. Download its JSON file, and keep it outside the project folder.
6. In `.env`, set `GOOGLE_CLIENT_SECRETS_FILE` to the full path of that file. Restart the app.
7. Open **Publishing** and press **Connect YouTube**.

While the consent screen is in "Testing", Google ends the connection after seven days and you must connect again. YouTube also keeps videos **private** when they are uploaded through a project that has not passed its API audit.

## 3. Pictures and voices

Open **AI providers > Pictures and voices**, add a service and press **Test**.

| Service | Makes | Cost |
|---|---|---|
| Microsoft Edge voices | Narration | Free, built in. Sends the text to Microsoft |
| Piper, Windows voices | Narration | Free, on your computer |
| ComfyUI | Pictures | Free, on your graphics card. Enter a checkpoint file name, or paste a workflow saved with "Export (API)" |
| Stable Diffusion WebUI (AUTOMATIC1111, Forge) | Pictures | Free, on your graphics card. Start it with `--api` |
| OpenAI-compatible images | Pictures | Paid |
| OpenAI-compatible speech | Narration | Paid, or free with a local server such as Kokoro-FastAPI |
| ElevenLabs | Narration | Paid beyond its free tier |

With 8 GB of video memory, use SD 1.5 or a small SDXL checkpoint, and do not run Ollama and a picture service at the same moment.

Enter the price per picture or per 1,000 characters. The app adds it to your costs and stops at your limits. It never changes to another service by itself.

## 4. Optional keys in `.env`

| Setting | Gives you |
|---|---|
| `BRAVE_SEARCH_API_KEY` | Full web search in research. Without it, Wikipedia is searched |
| `YOUTUBE_API_KEY` | Competing videos and their view counts |
| `PEXELS_API_KEY` | Pexels stock footage |
| `PIPER_VOICE_MODEL` | Offline narration with Piper |
| `YTAI_OWNER_API_KEY` | A sign-in key. Required for access from another computer |

Restart the app after changing `.env`. `.env.example` lists every setting.

## What is sent where

- **AI providers** receive prompts, script text and research excerpts.
- **Voice and picture services** receive the narration or the prompt, and reference pictures that you choose.
- **YouTube** receives a video only after you approve that exact file.
- Local services (Ollama, ComfyUI, WebUI, Piper) keep everything on your computer.

Keys are stored encrypted. They are never shown again, logged, or included in a settings export.

## Status

All of these were tested with local stand-ins only. None has been contacted with a real account yet. Test each one with its **Test** button before you rely on it.
