# YouTube MCP Server

A small MCP server that gives Claude five tools:

- **youtube_search_videos** - search YouTube by keyword, get back titles,
  channels, descriptions, and links
- **youtube_get_video_details** - look up view count, like count, comment
  count, duration, and description for a specific video ID
- **youtube_get_transcript** - fetch the transcript (captions) for a video
  as plain text, with optional language selection
- **youtube_save_summary** - save a video summary to your Obsidian vault
  (organized by channel as markdown files)
- **youtube_read_knowledge_base** - read back saved summaries from your
  Obsidian vault (single channel or all channels)

## 1. Get a YouTube Data API key (free)

1. Go to https://console.cloud.google.com/
2. Create a new project (or pick an existing one) from the project dropdown
   at the top.
3. In the left sidebar, go to **APIs & Services > Library**.
4. Search for **"YouTube Data API v3"** and click **Enable**.
5. Go to **APIs & Services > Credentials**.
6. Click **Create Credentials > API key**. Copy the key it gives you.

This key is free for normal usage levels (10,000 "quota units" per day -
a search costs 100 units, a video lookup costs 1 unit, so this comfortably
covers personal use).

## 2. Install dependencies

From this folder, run:

```bash
pip install -r requirements.txt
```

(If you're on a system that blocks regular pip installs, add
`--break-system-packages` to that command.)

## 3. Set your API key and Obsidian path (optional)

Set the `YOUTUBE_API_KEY` environment variable to the key you copied in
step 1. On macOS/Linux:

```bash
export YOUTUBE_API_KEY="your-key-here"
```

On Windows (PowerShell):

```powershell
$env:YOUTUBE_API_KEY="your-key-here"
```

**Optional:** If you want to use the knowledge base tools (`youtube_save_summary`
and `youtube_read_knowledge_base`), also set `OBSIDIAN_YOUTUBE_PATH` to point
to a folder in your Obsidian vault:

```bash
export OBSIDIAN_YOUTUBE_PATH="/Users/username/Documents/Obsidian Vault/YouTube/"
```

On Windows:

```powershell
$env:OBSIDIAN_YOUTUBE_PATH="C:\Users\username\Documents\Obsidian Vault\YouTube\"
```

The path should end with a trailing slash and point to an existing folder (or
one that can be created). If you skip this, the search and transcript tools
will still work; only the knowledge base tools will return an error.

## 4. Test it runs

```bash
python server.py
```

It won't print much - MCP servers communicate over stdin/stdout, so a
quiet hang (no errors) means it started correctly. Press Ctrl+C to stop.

## 5. Connect it to Claude Desktop

Open Claude Desktop's config file:

- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

Add an entry like this (use the **full absolute path** to `server.py`,
and your real API key):

```json
{
  "mcpServers": {
    "youtube": {
      "command": "python3",
      "args": ["/absolute/path/to/youtube_mcp/server.py"],
      "env": {
        "YOUTUBE_API_KEY": "your-key-here"
      }
    }
  }
}
```

Save the file and fully restart Claude Desktop. You should now see a
tools icon indicating the "youtube" server is connected, and you can ask
things like:

> "Search YouTube for beginner Python tutorials and tell me which one has
> the most views"

Claude will call `youtube_search_videos`, then `youtube_get_video_details`
on the results, and summarize them for you.

You can also ask Claude to fetch transcripts:

> "Get the transcript for video ID dQw4w9WgXcQ"

Claude will call `youtube_get_transcript` and return the full text.

### Knowledge Base (Optional)

If you've set `OBSIDIAN_YOUTUBE_PATH`, you can save and retrieve video summaries:

> "Save a summary for the video 'The Art of Focus' from channel 'Cal Newport' with this summary: - Key point 1\n- Key point 2\n- Key point 3. Video URL: https://youtube.com/watch?v=dQw4w9WgXcQ"

Claude will call `youtube_save_summary` to store it in your Obsidian vault
under `Cal Newport.md`.

> "Show me all saved summaries for the Cal Newport channel"

Claude will call `youtube_read_knowledge_base` to retrieve them.

> "Show me my entire YouTube knowledge base"

Claude will retrieve summaries from all channels.

## Notes

- This server only **reads** public YouTube data - it can't upload videos,
  post comments, or change anything on your channel.
- The `youtube_search_videos` and `youtube_get_video_details` tools use the
  YouTube Data API v3 (which requires an API key and has a 10,000 quota units
  per day limit). The `youtube_get_transcript` tool does not use the API and
  has no quota limits.
- If you ever see a 403 error on search or video details, double check that
  the YouTube Data API v3 is enabled for your Google Cloud project and that
  you haven't exceeded the daily quota.
- The `youtube_save_summary` and `youtube_read_knowledge_base` tools are
  optional and require `OBSIDIAN_YOUTUBE_PATH` to be set. They create and
  read markdown files in your Obsidian vault, with each channel getting its
  own file. Duplicate detection works via embedded video IDs in HTML comments.
