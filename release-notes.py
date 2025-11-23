from pathlib import Path
from dotenv import load_dotenv
import datetime
import chardet
import asyncio
from typing import Optional

from google.adk.agents import Agent, SequentialAgent, ParallelAgent, LoopAgent
from google.adk.tools import FunctionTool, preload_memory
from google.adk.runners import InMemoryRunner
from google.adk.models.google_llm import Gemini
from google.genai import types
from google.adk.plugins import LoggingPlugin


load_dotenv()  # load environment variables from .env if present

# ----------------------
# Configuration
# ----------------------
retry_config = types.HttpRetryOptions(
    attempts=5, exp_base=7, initial_delay=1, http_status_codes=[429, 500, 503, 504]
)

MODEL = "gemini-2.5-flash-lite"


# ----------------------
# Small helper tools (plain Python functions)
# ----------------------
def get_git_logs_tool():
    """
    Loads all *.txt files from ./logs and returns a dict with 'status' and 'logs' list.
    This is a simple synchronous tool that returns content to the agent as a function-call result.
    """
    logs = []
    logs_folder = Path("./logs")
    if not logs_folder.exists():
        return {"status": "error", "message": "Logs folder does not exist."}

    for log_file in logs_folder.glob("*.txt"):
        try:
            raw = log_file.read_bytes()
            enc = chardet.detect(raw)["encoding"] or "utf-8"
            with open(log_file, "r", encoding=enc, errors="ignore") as f:
                logs.append(f.read())
        except Exception as e:
            # skip unreadable files but continue
            logs.append(f"[ERROR READING {log_file.name}: {e}]")

    if not logs:
        return {"status": "error", "message": "No log files found."}
    return {"status": "success", "logs": logs}


def save_release_notes_tool(release_notes: str, name_hint: Optional[str] = None):
    """
    Save release notes to ./releases/release_<timestamp>[_hint].txt and return filepath.
    Agents will call this tool with the final release note text.
    """
    release_folder = Path("./releases")
    release_folder.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_hint = ""
    if name_hint:
        # sanitize simple spaces to underscores, keep simple
        safe_hint = "_" + "".join(c if c.isalnum() else "_" for c in name_hint)[:50]
    filename = release_folder / f"release_{ts}{safe_hint}.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(release_notes)
    return {"status": "saved", "file": str(filename)}


# A simple "exit" function for LoopAgent semantics
def exit_refinement_loop():
    """Return an approval signal for the LoopAgent refiner to call."""
    return {"status": "approved", "message": "Approved - exit loop"}


# ----------------------
# Wrap python functions in FunctionTool as ADK expects
# ----------------------
get_git_logs_fn_tool = FunctionTool(get_git_logs_tool)
save_release_notes_fn_tool = FunctionTool(save_release_notes_tool)
exit_loop_fn_tool = FunctionTool(exit_refinement_loop)

# ----------------------
# Build Agents
# ----------------------

# 1) Fetch logs: agent that calls the get_git_logs_tool (we expose it as a tool).
#    We'll make a lightweight agent that uses the tool and stores 'raw_logs'.
LogAgent = Agent(
    name="LogAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Your job: call the provided get_git_logs tool (a function) to fetch commit logs from local files.
    After calling the tool, produce a brief summary of what's in the logs (1-3 sentences)
    and also save the raw logs into the agent state as 'raw_logs' (list of strings).
    Use the tool result responsibly and ensure you include a named output 'raw_logs' when returning.
    """,
    tools=[get_git_logs_fn_tool],
    output_key="raw_logs",
)

# 2) Draft generator: Transform raw logs -> initial release notes draft
DraftAgent = Agent(
    name="DraftAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    You are a professional release notes writer.

    Input variable available: {raw_logs} (list of commit log strings)

    You MUST convert commit messages into structured release notes using the exact template below.
    If there is no information for a specific section, still include the section header and write "No updates in this release".

    --- TEMPLATE (do not modify markdown, emojis or section order) ---

    🎉 Release Notes  
    Version: vX.Y.Z | Date: YYYY-MM-DD  

    🌐 Web (Frontend)

    New Features:
    ✨ Title – description

    Bug Fixes:
    🐛 Title – description


    🛠️ API (Backend)

    New Endpoints / Features:
    🔌 Title – description

    Bug Fixes / Enhancements:
    🐞 Title – description
    ⚡ Improvement – description


    💡 Note:
    Please use this thread for all conversations, questions, and findings related to this version.

    ------------------------------------------------------------

    RULES
    - Parse commit logs to decide which items belong in frontend vs backend.
    - Resolve duplicates automatically.
    - If commit contains ticket numbers, remove the ticket code and only keep the human-friendly name.
    - Clean, short, professional language.
    - Do not add made-up features.
    - Do not include generic text like "based on logs" or "generated automatically".
    - Output ONLY the final formatted release notes text, no markdown code fences (```), no JSON and no disclaimers.
    """,
    output_key="initial_release_notes",
)

# 3) Critic: evaluates draft and either says "APPROVED" exactly, or returns 2-3 suggestions.
CriticAgent = Agent(
    name="CriticAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Evaluate the release notes draft from {initial_release_notes}.

    Check these conditions strictly:
    - Every section from the required template is present
    - No missing section headers  
    - Uses correct emojis and markdown formatting
    - Version and date are realistic (not placeholder vX.Y.Z or YYYY-MM-DD)
    - No placeholder text (e.g., "Fix 1", "Feature 1")
    - No irrelevant content
    - Professional tone and concise bullet points
    - Date format is YYYY-MM-DD
    - No markdown code fences (like ```markdown or ``` or ```release)
    - Items are in the correct sections (Frontend vs Backend)

    CRITICAL INSTRUCTION:
    If ALL conditions above are met, you MUST respond with ONLY the single word:
    APPROVED
    
    (No other text, no explanation, no praise - just the word APPROVED)

    If ANY condition is not met, provide 2-4 specific, actionable suggestions for improvement.
    Do NOT rewrite the draft yourself.
    """,
    output_key="critique",
)

# 4) Refiner: Apply critique feedback or pass through if approved
RefinerAgent = Agent(
    name="RefinerAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Review the critique: {critique}
    
    - If critique is the single word "APPROVED" with no other text:
      Output the draft from {initial_release_notes} exactly as-is without any changes.
    
    - Otherwise:
      Take the draft from {initial_release_notes} and rewrite it to address 
      each specific critique point. Output only the improved release notes.
      
    Always output the full release notes document.
    """,
    output_key="initial_release_notes",
)

# Loop agent: runs CriticAgent and RefinerAgent until approved or max iterations reached.
# The loop will exit when max_iterations is reached or when stable output is achieved
RefinementLoop = LoopAgent(
    name="RefinementLoop",
    sub_agents=[CriticAgent, RefinerAgent],
    max_iterations=2,  # Run critic->refiner twice maximum
)

# 5) Finalizer: Capture the final approved release notes
FinalizerAgent = Agent(
    name="FinalizerAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Output the final approved release notes from {initial_release_notes}.
    
    The refinement loop has completed and this contains the final version.
    Output it unchanged. This will become the final_release_notes.
    """,
    output_key="final_release_notes",
)

# 6) Analyzer Agent: Analyze the final release notes for highlights, risks, and recommendations.
#    Uses preload_memory to optionally compare with prior releases.
AnalyzerAgent = Agent(
    name="AnalyzerAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Analyze the release notes provided in {final_release_notes}.
    Produce a JSON-like structured analysis with keys:
      - highlights: list of 3-6 top highlights
      - risks: list of potential risks or migration issues
      - recommended_actions: list of recommended next steps for consumers
    If helpful, use preload_memory to load prior release summaries for context.
    """,
    tools=[preload_memory],  # allow memory access for comparisons
    output_key="analysis",
)

# 7) Save agent that calls save_release_notes_tool (FunctionTool)
SaveAgent = Agent(
    name="SaveAgent",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    You must save the release notes and then report the result.
    
    The release notes to save: {final_release_notes}
    
    Step 1: Call the save_release_notes tool to save the file.
    Step 2: IMPORTANT - After the tool responds, you MUST output a message in this format:
    
    "✅ Release notes saved successfully to: [insert filename from tool result here]"
    
    Do not end your response until you have output this confirmation message.
    """,
    tools=[save_release_notes_fn_tool],
    output_key="save_result",
)

# 8) Aggregator: combine outputs from AnalyzerAgent and SaveAgent
Aggregator = Agent(
    name="Aggregator",
    model=Gemini(model=MODEL, retry_options=retry_config),
    instruction="""
    Combine the results:
      - final release notes: {final_release_notes}
      - analysis: {analysis}
      - save_result: {save_result}
    Produce a short report for stakeholders (3-6 bullets) summarizing what's saved, key highlights, and recommended actions.
    """,
    output_key="stakeholder_report",
)

# ----------------------
# Compose the full pipeline
# ----------------------
# Stage 1: Log fetch -> Draft
stage_fetch_and_draft = SequentialAgent(
    name="FetchAndDraft", sub_agents=[LogAgent, DraftAgent]
)

# Stage 2: Parallel save + analysis (independent)
parallel_save_and_analysis = ParallelAgent(
    name="SaveAndAnalyzeParallel", sub_agents=[SaveAgent, AnalyzerAgent]
)

# Root pipeline: sequentially run fetch->draft, refinement loop, finalizer, then parallel save/analyze and aggregator.
FullPipeline = SequentialAgent(
    name="FullReleaseNotesPipeline",
    sub_agents=[
        stage_fetch_and_draft,
        RefinementLoop,
        FinalizerAgent,  # NEW: Creates final_release_notes variable
        parallel_save_and_analysis,
        Aggregator,
    ],
)


# ----------------------
# Runner helper for debug / execution
# ----------------------
async def run_pipeline(prompt: str = None):
    runner = InMemoryRunner(
        agent=FullPipeline,
        plugins=[
            LoggingPlugin(),
        ],
    )
    result = await runner.run_debug(
        prompt or "Generate release notes from repository logs."
    )
    return result


if __name__ == "__main__":
    result = asyncio.run(run_pipeline())
    print("\n\n🚀 FINAL RESULT:")
    print(result)