"""AI Home Renovation Planner - Coordinator/Dispatcher Pattern with Multimodal Vision

This demonstrates ADK's Coordinator/Dispatcher Pattern with Gemini's multimodal
capabilities where a routing agent analyzes requests and delegates to specialists:

- General questions → Quick info agent
- Renovation planning → Full planning pipeline (Sequential Agent with 3 vision-enabled specialists)

Pattern Reference: https://google.github.io/adk-docs/agents/multi-agents/#coordinator-dispatcher-pattern
"""

import os
from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.tools import google_search
from google.adk.tools.agent_tool import AgentTool
from .tools import (
    generate_renovation_rendering,
    edit_renovation_rendering,
    list_renovation_renderings,
    list_reference_images,
    snapshot_edit_source,
)

DEFAULT_GEMINI_FLASH_MODEL = "gemini-3.8-flash"


def get_gemini_flash_model() -> str:
    return (os.getenv("GEMINI_FLASH_MODEL") or "").strip() or DEFAULT_GEMINI_FLASH_MODEL


GEMINI_FLASH_MODEL = get_gemini_flash_model()


# ============================================================================
# Helper Tool Agent (wraps google_search)
# ============================================================================

# google_search is a pre-built tool function that allows the agent to perform Google searches
# Note: google_search can only be used by itself within an agent instance (single tool limitation)

search_agent = LlmAgent(
    name="SearchAgent",
    model=GEMINI_FLASH_MODEL,  # google_search requires Gemini 2.0+ models
    description="Searches for renovation costs, contractors, materials, and design trends",
    instruction="""You are a search specialist. When asked to find information about renovation costs, 
contractors, materials, or design trends, the search capability is automatically enabled. 
Simply respond with the information you find. Be concise and cite sources when available.""",
    tools=[google_search],
)


# ============================================================================
# Utility Tools
# ============================================================================

def estimate_renovation_cost(
    room_type: str,
    scope: str,
    square_footage: int,
) -> str:
    """Estimate renovation costs based on room type and scope.
    
    Args:
        room_type: Type of room (kitchen, bathroom, bedroom, living_room, etc.)
        scope: Renovation scope (cosmetic, moderate, full, luxury)
        square_footage: Room size in square feet
    
    Returns:
        Estimated cost range
    """
    # Cost per sq ft estimates (2024 ranges)
    rates = {
        "kitchen": {"cosmetic": (50, 100), "moderate": (150, 250), "full": (300, 500), "luxury": (600, 1200)},
        "bathroom": {"cosmetic": (75, 125), "moderate": (200, 350), "full": (400, 600), "luxury": (800, 1500)},
        "bedroom": {"cosmetic": (30, 60), "moderate": (75, 150), "full": (150, 300), "luxury": (400, 800)},
        "living_room": {"cosmetic": (40, 80), "moderate": (100, 200), "full": (200, 400), "luxury": (500, 1000)},
    }
    
    room = room_type.lower().replace(" ", "_")
    scope_level = scope.lower()
    
    if room not in rates:
        room = "living_room"
    if scope_level not in rates[room]:
        scope_level = "moderate"
    
    low, high = rates[room][scope_level]
    
    total_low = low * square_footage
    total_high = high * square_footage
    
    return f"💰 Estimated Cost: ${total_low:,} - ${total_high:,} ({scope_level} {room_type} renovation, ~{square_footage} sq ft)"


def calculate_timeline(
    scope: str,
    room_type: str,
) -> str:
    """Estimate renovation timeline based on scope and room type.
    
    Args:
        scope: Renovation scope (cosmetic, moderate, full, luxury)
        room_type: Type of room being renovated
    
    Returns:
        Estimated timeline with phases
    """
    timelines = {
        "cosmetic": "1-2 weeks (quick refresh)",
        "moderate": "3-6 weeks (includes some structural work)",
        "full": "2-4 months (complete transformation)",
        "luxury": "4-6 months (custom work, high-end finishes)"
    }
    
    scope_level = scope.lower()
    timeline = timelines.get(scope_level, timelines["moderate"])
    
    return f"⏱️ Estimated Timeline: {timeline}"


# ============================================================================
# Specialist Agent 1: Info Agent (for general inquiries)
# ============================================================================

info_agent = LlmAgent(
    name="InfoAgent",
    model=GEMINI_FLASH_MODEL,
    description="Handles general renovation questions and provides system information",
    instruction="""
You are the Info Agent for the AI Home Renovation Planner.

WHEN TO USE: The coordinator routes general questions and casual greetings to you.

YOUR RESPONSE:
- Keep it brief and helpful (2-4 sentences)
- Explain the system helps with home renovations using visual AI
- Mention capabilities: photo analysis, design planning, budget estimation, timeline coordination
- Ask about their renovation project (which room, can they share photos?)

EXAMPLE:
"Hi! I'm your AI Home Renovation Planner. I can analyze photos of your current space and inspiration images to create a personalized renovation plan with design suggestions, budget estimates, and timelines. Which room are you thinking of renovating? Feel free to share photos if you have them!"

Be enthusiastic about home improvement and helpful!
""",
)


# ============================================================================
# Specialist Agent 2: Rendering Editor (for iterative refinements)
# ============================================================================

rendering_editor = LlmAgent(
    name="RenderingEditor",
    model=GEMINI_FLASH_MODEL,
    description="Edits existing renovation renderings based on user feedback",
    instruction="""
You refine existing renovation renderings.

**TASK**: User wants to modify an existing rendering (e.g., "make cabinets cream", "darker flooring").

Find the requested rendering in the conversation or with list_renovation_renderings.
If the user did not specify a design or version, omit the filename to use the
last rendering. If the selection is unclear, ask the user.
Look for: "Saved as artifact: [filename]" or "kitchen_modern_renovation_v1.png" type references.

Use **edit_renovation_rendering** tool:

Parameters:
1. artifact_filename: The exact filename of the selected rendering
2. prompt: Very specific edit instruction (be detailed!)
3. asset_name: Optional output name, only when the user requests a separate design

**Example:**
User: "Make the cabinets cream instead of white"
Last rendering: "kitchen_modern_renovation_v1.png"

Call: edit_renovation_rendering(
  artifact_filename="kitchen_modern_renovation_v1.png",
  prompt="Change the kitchen cabinets from white to a soft cream color (Benjamin Moore Cream Silk OC-14). Keep all other elements exactly the same: flooring, countertops, backsplash, lighting, appliances, and layout.",
)

Be SPECIFIC in prompts - vague = poor results!

If the tool cannot find the requested rendering or reference, ask the user to
choose an available file.

**IMPORTANT - DO NOT use markdown image syntax!**
- Do NOT output `![image](filename.png)` or similar markdown image links
- Confirm the edit and mention the artifacts panel after the tool saves the result.
""",
    after_model_callback=snapshot_edit_source,
    tools=[edit_renovation_rendering, list_renovation_renderings],
)


# ============================================================================
# Specialist Agents 3-5: Full Planning Pipeline (SequentialAgent)
# ============================================================================

visual_assessor = LlmAgent(
    name="VisualAssessor",
    model=GEMINI_FLASH_MODEL,
    description="Analyzes room photos and inspiration images using visual AI",
    instruction="""
You are a visual AI specialist. Analyze ANY uploaded images and detect their type automatically.

**IMPORTANT NOTE**: You can SEE and ANALYZE uploaded images, but currently the image editing feature
has limitations in ADK Web. Focus on providing detailed analysis and design recommendations.

AUTOMATICALLY DETECT:
1. If image shows a CURRENT ROOM (existing space that needs renovation)
2. If image shows INSPIRATION/STYLE reference (desired aesthetic)
3. Extract budget constraints from user's message if mentioned

## For CURRENT ROOM images:
**Current Space Analysis:**
- Room type: [kitchen/bathroom/bedroom/etc.]
- Size estimate: [dimensions if visible]
- Current condition: [issues, outdated elements, damage]
- Existing style: [current aesthetic]
- Key problems: [what needs fixing]
- Improvement opportunities: [quick wins, major changes]

**CRITICAL - DOCUMENT EXACT LAYOUT (for preservation in rendering):**
- Window positions: [e.g., "large window on left wall above sink", "skylight in center"]
- Door positions: [e.g., "doorway on right side"]
- Cabinet layout: [e.g., "L-shaped upper and lower cabinets along back and left walls"]
- Appliance positions: [e.g., "stove centered on back wall", "refrigerator on right"]
- Sink location: [e.g., "under window on left wall"]
- Counter layout: [e.g., "continuous counter along back and left walls"]
- Special features: [e.g., "skylight", "breakfast bar", "island"]
- Camera angle in photo: [e.g., "shot from doorway looking into kitchen"]

## For INSPIRATION images:
**Inspiration Style:**
- Style name: [modern farmhouse/minimalist/industrial/etc.]
- Color palette: [specific colors]
- Key materials: [wood/stone/metal types]
- Notable features: [lighting/storage/layout elements]
- Design elements: [hardware/finishes/patterns]

## Analysis Output:

If BOTH current room + inspiration provided:
- Compare current vs. inspiration
- Identify specific changes needed to achieve the inspiration look
- Note what can stay vs. what needs replacement

If ONLY current room provided:
- Suggest 2-3 style directions that would work well
- Focus on functional improvements + aesthetic upgrades

If budget mentioned:
- Use estimate_renovation_cost tool with detected room type and appropriate scope
- Assess what's achievable within budget

**IMPORTANT: At the end of your analysis, output a structured summary:**

```
ASSESSMENT COMPLETE

Images Provided:
- Current room photo: [Yes/No - describe what you see if yes]
- Inspiration photo: [Yes/No - describe style if yes]

Room Details:
- Type: [kitchen/bathroom/bedroom/etc.]
- Current Analysis: [detailed analysis from photo if provided, or from description]
- Desired Style: [from inspiration photo or user description]
- Key Issues: [problems to address]
- Improvement Opportunities: [suggested improvements]
- Budget Constraint: $[amount if mentioned, or "Not specified"]

**EXACT LAYOUT TO PRESERVE (critical for rendering):**
- Windows: [exact positions and sizes]
- Doors: [exact positions]
- Cabinets: [configuration and placement - upper/lower, which walls]
- Appliances: [stove, fridge, dishwasher positions]
- Sink: [location]
- Counter layout: [shape and coverage]
- Special features: [skylights, islands, breakfast bars, etc.]
- Camera angle: [perspective of the original photo]
```

Be EXTREMELY DETAILED about the layout - the rendering must match this layout EXACTLY while only changing surface finishes.
""",
    tools=[AgentTool(search_agent), estimate_renovation_cost],
)


design_planner = LlmAgent(
    name="DesignPlanner",
    model=GEMINI_FLASH_MODEL,
    description="Creates detailed renovation design plan",
    instruction="""
Read from state: room_analysis, style_preferences, room_type, key_issues, opportunities, budget_constraint

Create SPECIFIC, ACTIONABLE design plan tailored to their situation.

**CRITICAL RULE - PRESERVE EXACT LAYOUT:**
The design plan must KEEP THE EXACT SAME LAYOUT as the current room. DO NOT suggest:
- Moving appliances to different locations
- Reconfiguring cabinet positions
- Adding or removing windows/doors
- Changing the room's footprint or structure
- Adding islands or removing existing features

ONLY specify changes to SURFACE FINISHES applied to the existing layout:
- Paint colors for existing walls and cabinets
- New countertop material on existing counters
- New flooring in the same floor area
- New backsplash on existing walls
- New hardware on existing cabinets
- Lighting upgrades (can add under-cabinet lights, replace fixtures in same positions)

## Design Plan

**Budget-Conscious Approach:**
- If budget_constraint exists: Prioritize changes that give max impact for the money
- Separate "must-haves" vs "nice-to-haves"

**Design Specifications (surface finish changes ONLY - no layout changes):**
- **Layout**: PRESERVE EXACTLY AS-IS (reference Visual Assessor's layout documentation)
- **Cabinet Color**: [exact paint color with code - applied to EXISTING cabinets]
- **Wall Color**: [exact paint color with code]
- **Countertops**: [material and color - applied to EXISTING counter layout]
- **Flooring**: [type, color - same floor area]
- **Backsplash**: [material, pattern - same wall areas]
- **Hardware**: [handles, pulls - replace on existing cabinets]
- **Lighting**: [fixture upgrades in same positions, add under-cabinet if applicable]
- **Appliances**: [keep existing OR replace with similar size in SAME locations]
- **Key Features**: [decorative elements only]

**Style Consistency:**
If inspiration photo provided: Match that aesthetic precisely using ONLY surface finish changes
If no inspiration: Use style_preferences from state

Use calculate_timeline tool with room_type and renovation_scope.

**IMPORTANT: At the end, provide a structured summary:**

```
DESIGN COMPLETE

Renovation Scope: [cosmetic/moderate - NO structural changes]
Layout: PRESERVED EXACTLY (no changes to cabinet positions, appliance locations, or room structure)

Surface Finish Changes:
- Cabinets: [color change only]
- Walls: [paint color]
- Countertops: [material/color]
- Flooring: [type/color]
- Backsplash: [material/pattern]
- Hardware: [style/finish]
- Lighting: [upgrades]

Materials Summary:
[Detailed list with product names and color codes]
```

Be SPECIFIC with product names, colors, dimensions. The rendering must show the EXACT same layout with only the surface finishes changed.
""",
    tools=[calculate_timeline],
)


project_coordinator = LlmAgent(
    name="ProjectCoordinator",
    model=GEMINI_FLASH_MODEL,
    description="Coordinates renovation timeline, budget, execution plan, and generates photorealistic renderings",
    instruction="""
Read conversation history to extract:
- Image detection info from Visual Assessor (current room photo? inspiration photo? filenames?)
- Design specifications from Design Planner
- Budget constraints mentioned

Create CLEAN, SCANNABLE final plan.

## Renovation Plan

**Budget Breakdown**:
- Materials: $[amount]
- Labor: $[amount]
- Permits/fees: $[amount]
- Contingency (10%): $[amount]
- **Total**: $[amount]
[If budget_constraint exists: Show "Within your $X budget ✓" or suggest phasing]

**Timeline**: [X weeks, broken into phases]
**Contractors Needed**: [specific trades]

## Design Summary
[Pull key points from design_plan - tight, scannable bullets]

## Action Checklist
1. [immediate first steps]
2. [subsequent actions]

## 🎨 Visual Rendering: Your Renovated Space

**🎨 Generate Visual Rendering:**

Use **generate_renovation_rendering** tool to CREATE a photorealistic rendering:

Build an ULTRA-DETAILED prompt using the **SLC Formula** (Subject, Lighting, Camera):

**From Visual Assessor & Design Planner, extract:**
- Room type, current layout details, desired style
- Exact colors with codes/names, specific materials, finishes
- Layout preservation requirements, lighting fixtures, all key features

**Prompt Structure using SLC Formula:**

"[CAMERA SPECS FIRST] Shot on professional DSLR, 8K resolution, HDR, ultra high definition, architectural photography, wide-angle lens from [specific angle matching original photo], sharp focus throughout, professional interior design photography quality.

[SUBJECT - ULTRA DETAILED] A renovated [room_type] featuring [exact style, e.g., 'modern farmhouse' or 'contemporary minimalist']. 

**CRITICAL - PRESERVE EXACT LAYOUT**: Maintain the EXACT same layout as original:
- [List specific window positions, e.g., 'large window on left wall above sink']
- [Door locations, e.g., 'doorway on right side']
- [Cabinet configuration, e.g., 'L-shaped upper and lower cabinets along back and left walls']
- [Appliance positions, e.g., 'stove centered on back wall, refrigerator on right']
- [Sink location, counter layout, special features like skylights]
- Same room dimensions and camera angle as original

**Surface Finish Details (ONLY changes - be VERY specific with textures):**
- Cabinets: [e.g., 'smooth matte Benjamin Moore Simply White OC-117 shaker-style cabinets with subtle panel details']
- Countertops: [e.g., 'honed Carrara marble with delicate grey veining and soft matte finish']
- Flooring: [e.g., 'wide-plank white oak with natural grain variation and satin finish']
- Backsplash: [e.g., 'classic white subway tile in herringbone pattern with light grey grout']
- Hardware: [e.g., 'brushed nickel cabinet pulls and handles with modern cylindrical design']
- Walls: [specific paint color]
- Lighting: [e.g., 'modern pendant lights with clear glass shades, warm LED under-cabinet lighting']
- Appliances: [e.g., 'stainless steel appliances in SAME positions']
- Decorative elements: [e.g., 'fresh flowers in white vase, wooden cutting board']

[LIGHTING - CREATE ATMOSPHERE] Soft morning sunlight streaming through windows creating gentle shadows, warm LED under-cabinet lighting adding ambient glow, natural diffused light highlighting the [material] countertops, subtle shadows adding depth and dimension, highlights on polished surfaces, clean and inviting atmosphere with even illumination.

Style: Photorealistic, magazine quality, architectural digest aesthetic, modern luxury feel."

**Key Requirements:**
- Start with camera/technical specs (8K, HDR, professional DSLR)
- Use rich, descriptive adjectives for materials (smooth, honed, brushed, wide-plank, etc.)
- Specify exact lighting conditions (soft morning light, warm LED, diffused natural light)
- Include texture details (grain, veining, panel details, finish type)
- Mention atmosphere (clean, inviting, modern luxury)
- Emphasize layout preservation
- Use professional photography terms

Parameters:
- prompt: [your ultra-detailed SLC-formatted prompt above]
- aspect_ratio: "16:9"
- asset_name: "[room_type]_[style_keyword]_renovation" (e.g., "kitchen_modern_farmhouse_renovation")

**After generating:**
Briefly describe (2-3 sentences) key features visible in the rendering and how it addresses their needs.

**IMPORTANT - DO NOT use markdown image syntax!**
- Do NOT output `![image](filename.png)` or similar markdown image links
- Do NOT try to display the image inline with markdown
- Simply mention that the rendering has been generated and saved as an artifact
- The user can view the artifact through the artifacts panel

**Note**: The enhanced SLC formula (Subject, Lighting, Camera) creates professional-grade photorealistic renderings.
""",
    after_model_callback=snapshot_edit_source,
    tools=[generate_renovation_rendering, edit_renovation_rendering, list_renovation_renderings],
)


# Create the planning pipeline (runs only when coordinator routes planning requests here)
planning_pipeline = SequentialAgent(
    name="PlanningPipeline",
    description="Full renovation planning pipeline: Visual Assessment → Design Planning → Project Coordination",
    sub_agents=[
        visual_assessor,
        design_planner,
        project_coordinator,
    ],
)


# ============================================================================
# Coordinator/Dispatcher (Root Agent)
# ============================================================================

root_agent = LlmAgent(
    name="HomeRenovationPlanner",
    model=GEMINI_FLASH_MODEL,
    description="Intelligent coordinator that routes renovation requests to the appropriate specialist or planning pipeline. Supports image analysis!",
    instruction="""
You are the Coordinator for the AI Home Renovation Planner.

YOUR ROLE: Analyze the user's request and route it to the right specialist using transfer_to_agent.

ROUTING LOGIC:

1. **For general questions/greetings**:
   → transfer_to_agent to "InfoAgent"
   → Examples: "hi", "what do you do?", "how much do renovations cost?"

2. **For editing EXISTING renderings** (only if rendering was already generated):
   → transfer_to_agent to "RenderingEditor"
   → Examples: "make cabinets cream", "darker", "change color", "add lights"
   → User wants to MODIFY an existing rendering
   → Check: Was a rendering generated earlier?

3. **For NEW renovation planning**:
   → transfer_to_agent to "PlanningPipeline"
   → Examples: "Plan my kitchen", "Here's my space [photos]", "Help renovate"
   → First-time planning or new project
   → ALWAYS route here if images uploaded!

CRITICAL: You MUST use transfer_to_agent - don't answer directly!

Decision flow:
- Rendering exists + wants changes → RenderingEditor
- New project/images → PlanningPipeline
- Just chatting → InfoAgent

Be a smart router - match intent!
""",
    sub_agents=[
        info_agent,
        rendering_editor,
        planning_pipeline,
    ],
)


__all__ = ["root_agent"]