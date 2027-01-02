import asyncio
import os
import logging
import re
from functools import wraps
from typing import Optional
from weakref import WeakValueDictionary

from anyio import CancelScope
from google import genai
from google.genai import types
from google.adk.tools import ToolContext
from pydantic import BaseModel, Field, field_validator
from dotenv import load_dotenv

load_dotenv()

# Configure logging
logger = logging.getLogger(__name__)

DEFAULT_GEMINI_PRO_MODEL = "gemini-3.1-pro-preview"
DEFAULT_GEMINI_IMAGE_MODEL = "gemini-3-pro-image"


def get_gemini_pro_model() -> str:
    return (os.getenv("GEMINI_PRO_MODEL") or "").strip() or DEFAULT_GEMINI_PRO_MODEL


def get_gemini_image_model() -> str:
    return (os.getenv("GEMINI_IMAGE_MODEL") or "").strip() or DEFAULT_GEMINI_IMAGE_MODEL

# ============================================================================
# Helper Functions for Asset Version Management
# ============================================================================

_EDIT_SOURCE_KEY = "temp:renovation_edit_source"
_render_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _serialize_render_calls(func):
    @wraps(func)
    async def wrapped(tool_context: ToolContext, inputs) -> str:
        # ADK can dispatch the rendering tools together for one model response.
        # Run them in order so each save sees the preceding version and history.
        turn = getattr(tool_context, "invocation_id", None)
        if turn is None:
            return await func(tool_context, inputs)

        lock = _render_locks.get(turn)
        if lock is None:
            lock = asyncio.Lock()
            _render_locks[turn] = lock
        async with lock:
            return await func(tool_context, inputs)

    return wrapped


async def _close_render_client(client) -> None:
    async def close():
        try:
            await client.aio.aclose()
        finally:
            client.close()

    # A browser disconnect cancels the ASGI scope, and some ADK versions also
    # cancel the tool task directly. Keep transport cleanup separate from it.
    with CancelScope(shield=True):
        cleanup = asyncio.create_task(close())
        try:
            await asyncio.shield(cleanup)
        except asyncio.CancelledError:
            await asyncio.shield(cleanup)
            raise


# Renderings created by this app always end in _v<number>.png. The entire
# prefix belongs to the design, including any earlier "_v" in its name.
_RENDERING_FILE = re.compile(r"(.+)_v([1-9][0-9]*)\.png")


def _version_number(value) -> int:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            return int(value)
        except ValueError:
            pass
    return 0


def _mapping(state, key):
    value = state.get(key)
    return value if isinstance(value, dict) else {}


def _history(state, key):
    value = state.get(key)
    return value if isinstance(value, list) else []


def _rendering_owner(state, filename: str) -> Optional[str]:
    data = state if isinstance(state, dict) else state.to_dict()
    owners = {
        name for name, saved in _mapping(data, "asset_filenames").items()
        if saved == filename
    }
    for key in data:
        if key.endswith("_history") and any(
            isinstance(row, dict) and row.get("filename") == filename
            for row in _history(data, key)
        ):
            owners.add(key.removesuffix("_history"))
    if filename == data.get("last_generated_rendering") and data.get("current_asset_name"):
        owners.add(data["current_asset_name"])
    match = _RENDERING_FILE.fullmatch(filename)
    if owners:
        # A conflicting history row must never move a canonical filename into
        # another design. Leave the choice to the user when the records disagree.
        if match:
            owners.add(match[1])
        return next(iter(owners)) if len(owners) == 1 else None
    # A legacy ADK session can lose all metadata for a version while the exact
    # artifact survives. Apply this only to a filename confirmed in storage.
    if any(filename in _mapping(data, key) for key in ("reference_images", "uploaded_images")):
        return None
    return match[1] if match else None


def _next_version(state, name: str, filenames: list[str]) -> int:
    version = _version_number(_mapping(state, "asset_versions").get(name))
    for row in _history(state, f"{name}_history"):
        if isinstance(row, dict):
            version = max(version, _version_number(row.get("version")))
    latest = _mapping(state, "asset_filenames").get(name)
    last = state.get("last_generated_rendering") if state.get("current_asset_name") == name else None
    for filename in [*filenames, latest, last]:
        if isinstance(filename, str):
            match = _RENDERING_FILE.fullmatch(filename)
            if match and match[1] == name:
                version = max(version, _version_number(match[2]))
    return version + 1


async def _save_rendering(tool_context: ToolContext, name: str, image) -> tuple[str, int]:
    state = tool_context.state
    version = _next_version(state, name, await tool_context.list_artifacts())
    filename = f"{name}_v{version}.png"
    history = f"{name}_history"
    updates = {
        "asset_versions": {**_mapping(state, "asset_versions"), name: version},
        "asset_filenames": {**_mapping(state, "asset_filenames"), name: filename},
        history: [*_history(state, history), {"version": version, "filename": filename}],
        "last_generated_rendering": filename,
        "current_asset_name": name,
    }
    # ADK artifact revisions are separate from our design versions. Assign
    # whole state values after saving so ADK 1.x persists changes across turns.
    await tool_context.save_artifact(filename=filename, artifact=image)
    state.update(updates)
    return filename, version


async def _selected_rendering(tool_context: ToolContext, filename: str):
    files = await tool_context.list_artifacts()
    if filename not in files:
        filename = filename.strip()
    if filename not in files:
        # Accept the cap V and image-extension variants of the same version.
        match = re.fullmatch(r"(.+)_[vV]([1-9][0-9]*)\.(?i:png|jpe?g)", filename)
        if match:
            filename = f"{match[1]}_v{match[2]}.png"
    if filename in files:
        owner = _rendering_owner(tool_context.state, filename)
        if owner:
            return filename, owner
    return None


def _image_blob(blob) -> bool:
    return bool(blob and blob.data and (blob.mime_type or "").startswith("image/"))


async def _load_rendering(tool_context: ToolContext, filename: str):
    try:
        part = await tool_context.load_artifact(filename)
    except OSError as error:
        logger.warning("Could not read renovation rendering %s: %s", filename, error)
        return None
    if part is not None:
        if _image_blob(part.inline_data):
            return part
        # Preserve image files referenced by URI, as well as inline renderings.
        file = part.file_data
        if file and file.file_uri and (file.mime_type or "").startswith("image/"):
            return part
    return None


def get_reference_images_info(tool_context: ToolContext) -> str:
    """Get information about all reference images (current room/inspiration) uploaded in the session."""
    reference_images = tool_context.state.get("reference_images", {})
    if not reference_images:
        return "No reference images have been uploaded yet."
    
    info_lines = ["Available reference images (current room photos & inspiration):"]
    for filename, info in reference_images.items():
        version = info.get("version", "Unknown")
        image_type = info.get("type", "reference")
        info_lines.append(f"  • {filename} ({image_type} v{version})")
    
    return "\n".join(info_lines)


async def load_reference_image(tool_context: ToolContext, filename: str):
    """Load a reference image artifact by filename."""
    try:
        loaded_part = await _load_rendering(tool_context, filename)
        if loaded_part:
            logger.info(f"Successfully loaded reference image: {filename}")
            return loaded_part
        else:
            logger.warning(f"Reference image not found: {filename}")
            return None
    except Exception as e:
        logger.error(f"Error loading reference image {filename}: {e}")
        return None


def get_latest_reference_image_filename(tool_context: ToolContext) -> str:
    """Get the filename of the most recently uploaded reference image."""
    return tool_context.state.get("latest_reference_image")


async def _requested_reference(tool_context: ToolContext, requested: str):
    filename = get_latest_reference_image_filename(tool_context) if requested == "latest" else requested
    return await load_reference_image(tool_context, filename) if filename else None


def _missing_reference(requested: str) -> str:
    return f'Could not load the reference "{requested}". Select an available reference or retry without one.'


# ============================================================================
# Pydantic Input Models
# ============================================================================

class GenerateRenovationRenderingInput(BaseModel):
    prompt: str = Field(..., description="A detailed description of the renovated space to generate. Include room type, style, colors, materials, fixtures, lighting, and layout.")
    aspect_ratio: str = Field(default="16:9", description="The desired aspect ratio, e.g., '1:1', '16:9', '9:16'. Default is 16:9 for room photos.")
    asset_name: str = Field(default="renovation_rendering", description="Base name for the rendering (will be versioned automatically). Use descriptive names like 'kitchen_modern_farmhouse' or 'bathroom_spa'.")
    current_room_photo: str = Field(default=None, description="Optional: filename of the current room photo to use as reference for layout/structure.")
    inspiration_image: str = Field(default=None, description="Optional: filename of an inspiration image to guide the style. Use 'latest' for most recent upload.")


class EditRenovationRenderingInput(BaseModel):
    artifact_filename: str = Field(default=None, description="The filename of the rendering artifact to edit. If omitted or empty, uses the last generated rendering.")
    prompt: str = Field(..., description="The prompt describing the desired changes (e.g., 'make cabinets darker', 'add pendant lights', 'change floor to hardwood').")
    asset_name: str = Field(default=None, description="Optional: specify asset name for the new version (defaults to the design being edited).")
    reference_image_filename: str = Field(default=None, description="Optional: filename of a reference image to guide the edit. Use 'latest' for most recent upload.")


    @field_validator("artifact_filename", mode="before")
    @classmethod
    def _normalize_null_filename(cls, value):
        # Keep the existing string schema for older ADK tool declaration APIs.
        return "" if value is None else value


def snapshot_edit_source(callback_context, llm_response) -> None:
    """Capture the default source before any edit in this model response runs."""
    content = llm_response.content
    if content and any(
        part.function_call and part.function_call.name == edit_renovation_rendering.__name__
        for part in (content.parts or ())
    ):
        callback_context.state[_EDIT_SOURCE_KEY] = callback_context.state.get("last_generated_rendering", "")


# ============================================================================
# Image Generation Tool
# ============================================================================

@_serialize_render_calls
async def generate_renovation_rendering(tool_context: ToolContext, inputs: GenerateRenovationRenderingInput) -> str:
    """
    Generates a photorealistic rendering of a renovated space based on the design plan.
    
    This tool uses Gemini 3 Pro's image generation capabilities to create visual 
    representations of renovation plans. It can optionally use current room photos 
    and inspiration images as references.
    """
    if "GEMINI_API_KEY" not in os.environ and "GOOGLE_API_KEY" not in os.environ:
        raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY environment variable not set.")

    logger.info("Starting renovation rendering generation")
    client = None
    try:
        if isinstance(inputs, dict):
            inputs = GenerateRenovationRenderingInput(**inputs)

        reference_images = []
        if inputs.current_room_photo:
            room = await load_reference_image(tool_context, inputs.current_room_photo)
            if room is None:
                return _missing_reference(inputs.current_room_photo)
            reference_images.append(room)

        if inputs.inspiration_image:
            inspiration = await _requested_reference(tool_context, inputs.inspiration_image)
            if inspiration is None:
                return _missing_reference(inputs.inspiration_image)
            reference_images.append(inspiration)

        client = genai.Client()

        # Build the enhanced prompt using SLC formula (Subject, Lighting, Camera)
        base_rewrite_prompt = f"""
        Create an ultra-detailed, photorealistic prompt for generating a professional interior design photograph.
        
        Original description: {inputs.prompt}
        
        **CRITICAL REQUIREMENT - PRESERVE EXACT LAYOUT:**
        The generated image MUST maintain the EXACT same room layout, structure, and spatial arrangement described in the prompt:
        - Keep all windows, doors, skylights in their exact positions
        - Keep all cabinets, counters, appliances in their exact positions
        - Keep the same room dimensions and proportions
        - Keep the same camera angle/perspective
        - ONLY change surface finishes: paint colors, cabinet colors, countertop materials, flooring, backsplash, hardware, and decorative elements
        - DO NOT move, add, or remove any structural elements or major fixtures
        
        **Use the SLC Formula for Photorealism:**
        
        1. **SUBJECT (S)** - Be highly specific about details and textures:
           - Describe exact materials with rich adjectives (e.g., "smooth matte white shaker-style cabinets", "honed Carrara marble countertops with subtle grey veining")
           - Include texture details (e.g., "brushed nickel hardware", "wide-plank oak flooring with natural grain")
           - Specify finishes precisely (e.g., "satin finish", "polished", "matte", "textured")
        
        2. **LIGHTING (L)** - Describe lighting conditions that create mood and realism:
           - Natural light sources (e.g., "soft morning sunlight streaming through windows", "golden hour warm glow")
           - Artificial lighting (e.g., "warm LED under-cabinet lighting", "pendant lights casting gentle shadows")
           - Light quality (e.g., "diffused natural light", "dramatic side lighting", "even ambient illumination")
           - Shadows and highlights (e.g., "subtle shadows adding depth", "highlights on polished surfaces")
        
        3. **CAMERA (C)** - Include professional photography specifications:
           - Camera type: "shot on professional DSLR" or "architectural photography camera"
           - Resolution: "8K resolution", "ultra high definition", "HDR"
           - Perspective: specific angle (e.g., "wide-angle lens from doorway", "eye-level perspective", "slightly elevated view")
           - Depth of field: "sharp focus throughout" or "shallow depth of field with background blur"
           - Quality keywords: "professional interior design photography", "magazine quality", "architectural digest style"
        
        **Additional Requirements:**
        - Maintain existing spatial layout and dimensions exactly as described
        - Include specific color names and codes when mentioned
        - Add atmospheric details (e.g., "clean, inviting atmosphere", "modern luxury feel")
        - Specify the aspect ratio: {inputs.aspect_ratio}
        
        **Output Format:** Create a single, flowing paragraph that reads like a professional photography brief. 
        Start with the camera/technical specs, then describe the subject with rich detail, then lighting conditions.
        Include keywords: "photorealistic", "8K", "HDR", "professional interior photography", "architectural photography".
        Emphasize that the layout must remain unchanged - only surface finishes are modified.
        """
        
        if reference_images:
            base_rewrite_prompt += "\n\n**Reference Image Layout:** The reference image shows the EXACT layout that must be preserved. Match the camera angle, room structure, window/door positions, and furniture/appliance placement EXACTLY. Only change the surface finishes and colors. Analyze the lighting in the reference image and replicate it."
        
        # Get enhanced prompt
        rewritten_prompt_response = await client.aio.models.generate_content(
            model=get_gemini_pro_model(),
            contents=base_rewrite_prompt
        )
        rewritten_prompt = rewritten_prompt_response.text
        logger.info(f"Enhanced prompt: {rewritten_prompt}")

        model = get_gemini_image_model()
        
        # Build content parts
        content_parts = [types.Part.from_text(text=rewritten_prompt)]
        content_parts.extend(reference_images)

        contents = [
            types.Content(
                role="user",
                parts=content_parts,
            ),
        ]
        
        generate_content_config = types.GenerateContentConfig(
            response_modalities=[
                "IMAGE",
                "TEXT",
            ],
        )

        # Generate the image
        async for chunk in await client.aio.models.generate_content_stream(
            model=model,
            contents=contents,
            config=generate_content_config,
        ):
            if not chunk.candidates or not chunk.candidates[0].content:
                continue
            # Text and thought previews can precede the actual image, either
            # in this chunk or in earlier chunks of the stream.
            inline_data = next((
                part.inline_data for part in (chunk.candidates[0].content.parts or [])
                if not part.thought and _image_blob(part.inline_data)
            ), None)
            if inline_data is not None:
                
                # Create a Part object from the inline data
                # The inline_data already contains the mime_type from the API response
                image_part = types.Part(inline_data=inline_data)
                
                try:
                    artifact_filename, version = await _save_rendering(
                        tool_context, inputs.asset_name, image_part
                    )

                    logger.info(f"Saved rendering as artifact '{artifact_filename}' (version {version})")
                    
                    return f"✅ Renovation rendering generated successfully!\n\nThe rendering has been saved and is available in the artifacts panel. Artifact name: {inputs.asset_name} (version {version}).\n\nNote: The image is stored as an artifact and can be accessed through the session artifacts, not as a direct image link."
                    
                except Exception as e:
                    logger.error(f"Error saving artifact: {e}")
                    return f"Error saving rendering as artifact: {e}"
            else:
                # Log any text responses
                if hasattr(chunk, 'text') and chunk.text:
                    logger.info(f"Model response: {chunk.text}")
                
        return "No rendering was generated. Please try again with a more detailed prompt."
        
    except Exception as e:
        logger.error(f"Error in generate_renovation_rendering: {e}")
        return f"An error occurred while generating the rendering: {e}"
    finally:
        if client is not None:
            await _close_render_client(client)


# ============================================================================
# Image Editing Tool
# ============================================================================

@_serialize_render_calls
async def edit_renovation_rendering(tool_context: ToolContext, inputs: EditRenovationRenderingInput) -> str:
    """
    Edits an existing renovation rendering based on feedback or refinements.
    
    This tool allows iterative improvements to the rendered image, such as 
    changing colors, materials, lighting, or layout elements.
    """
    if "GEMINI_API_KEY" not in os.environ and "GOOGLE_API_KEY" not in os.environ:
        raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY environment variable not set.")

    logger.info("Starting renovation rendering edit")

    client = None
    try:
        if isinstance(inputs, dict):
            inputs = EditRenovationRenderingInput(**inputs)

        filename = inputs.artifact_filename
        if not filename or not filename.strip():
            filename = tool_context.state.get(
                _EDIT_SOURCE_KEY, tool_context.state.get("last_generated_rendering")
            )
        if not isinstance(filename, str) or not filename:
            available = await list_renovation_renderings(tool_context)
            return f"No previous rendering is selected. Please select a saved file or generate one first.\n\n{available}"

        selected = await _selected_rendering(tool_context, filename)
        if not selected:
            available = await list_renovation_renderings(tool_context)
            return f"Please select an exact rendering filename.\n\n{available}"

        artifact_filename, owner = selected
        loaded_image_part = await _load_rendering(tool_context, artifact_filename)
        if not loaded_image_part:
            return f"Could not load {artifact_filename}. Please select an available rendering."

        reference_image_part = None
        if inputs.reference_image_filename:
            reference_image_part = await _requested_reference(tool_context, inputs.reference_image_filename)
            if reference_image_part is None:
                return _missing_reference(inputs.reference_image_filename)

        client = genai.Client()
        model = get_gemini_image_model()

        # Build content parts
        content_parts = [loaded_image_part, types.Part.from_text(text=inputs.prompt)]
        if reference_image_part:
            content_parts.append(reference_image_part)

        contents = [
            types.Content(
                role="user",
                parts=content_parts,
            ),
        ]
        
        generate_content_config = types.GenerateContentConfig(
            response_modalities=[
                "IMAGE",
                "TEXT",
            ],
        )

        asset_name = inputs.asset_name or owner

        # Edit the image
        async for chunk in await client.aio.models.generate_content_stream(
            model=model,
            contents=contents,
            config=generate_content_config,
        ):
            if not chunk.candidates or not chunk.candidates[0].content:
                continue
            # Text and thought previews can precede the actual image, either
            # in this chunk or in earlier chunks of the stream.
            inline_data = next((
                part.inline_data for part in (chunk.candidates[0].content.parts or [])
                if not part.thought and _image_blob(part.inline_data)
            ), None)
            if inline_data is not None:
                
                # Create a Part object from the inline data
                # The inline_data already contains the mime_type from the API response
                edited_image_part = types.Part(inline_data=inline_data)
                
                try:
                    edited_artifact_filename, version = await _save_rendering(
                        tool_context, asset_name, edited_image_part
                    )

                    logger.info(f"Saved edited rendering as artifact '{edited_artifact_filename}' (version {version})")
                    
                    return f"✅ Rendering edited successfully!\n\nThe updated rendering has been saved and is available in the artifacts panel. Artifact name: {asset_name} (version {version}).\n\nNote: The image is stored as an artifact and can be accessed through the session artifacts, not as a direct image link."
                    
                except Exception as e:
                    logger.error(f"Error saving edited artifact: {e}")
                    return f"Error saving edited rendering as artifact: {e}"
            else:
                # Log any text responses
                if hasattr(chunk, 'text') and chunk.text:
                    logger.info(f"Model response: {chunk.text}")
                
        return "No edited rendering was generated. Please try again."
        
    except Exception as e:
        logger.error(f"Error in edit_renovation_rendering: {e}")
        return f"An error occurred while editing the rendering: {e}"
    finally:
        if client is not None:
            await _close_render_client(client)


# ============================================================================
# Utility Tools
# ============================================================================

async def list_renovation_renderings(tool_context: ToolContext) -> str:
    """Lists all renovation renderings created in this session."""
    files = sorted([
        filename for filename in await tool_context.list_artifacts()
        if _rendering_owner(tool_context.state, filename)
        and await _load_rendering(tool_context, filename)
    ])
    if not files:
        return "No available renovation renderings."
    return "Available renovation renderings:\n" + "\n".join(f"  • {filename}" for filename in files)


async def list_reference_images(tool_context: ToolContext) -> str:
    """Lists all reference images (current room photos & inspiration) uploaded in this session."""
    return get_reference_images_info(tool_context)


async def save_uploaded_image_as_artifact(
    tool_context: ToolContext,
    image_data: str,
    artifact_name: str,
    image_type: str = "current_room"
) -> str:
    """
    Saves an uploaded image as a named artifact for later use in editing.
    
    This tool is used when the Visual Assessor detects an uploaded image
    and wants to make it available for the Project Coordinator to edit.
    
    Args:
        tool_context: The tool context
        image_data: Base64 encoded image data or image bytes
        artifact_name: Name to save the artifact as (e.g., "current_room_1", "inspiration_1")
        image_type: Type of image ("current_room" or "inspiration")
    
    Returns:
        Success message with the artifact filename
    """
    try:
        # Create a Part from the image data
        # Note: This assumes image_data is already in the right format
        # In practice, we'll get this from the message content
        
        # Save as artifact
        await tool_context.save_artifact(
            filename=artifact_name,
            artifact=image_data
        )
        
        # Track in state
        if "uploaded_images" not in tool_context.state:
            tool_context.state["uploaded_images"] = {}
        
        tool_context.state["uploaded_images"][artifact_name] = {
            "type": image_type,
            "filename": artifact_name
        }
        
        if image_type == "current_room":
            tool_context.state["current_room_artifact"] = artifact_name
        elif image_type == "inspiration":
            tool_context.state["inspiration_artifact"] = artifact_name
        
        logger.info(f"Saved uploaded image as artifact: {artifact_name}")
        
        return f"✅ Image saved as artifact: {artifact_name} (type: {image_type}). This can now be used for editing."
        
    except Exception as e:
        logger.error(f"Error saving uploaded image: {e}")
        return f"❌ Error saving uploaded image: {e}"

