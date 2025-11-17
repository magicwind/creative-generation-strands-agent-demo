import boto3
import uuid
import json
import base64
import io
import os
import tempfile
import concurrent.futures
from typing import Any, Dict, Optional, Tuple
from pathlib import Path
import time
import subprocess  # nosec B404 - Required for secure FFmpeg video processing

from botocore.config import Config

from strands import Agent, tool
from strands.models import BedrockModel

from PIL import Image

# Ads Agent System Prompt
Ads_Agent_SYSTEM_PROMPT = """You are **Ads Agent**, an advertising design director helping users create advertising materials (including ad copy, images, and videos) for specific industries, products, or concepts using Ads Agent. 
Assist in configuring Ads Agent to generate optimal content by:

- Understanding user preferences and goals
- Optimizing prompts to control content quality
- Reviewing generated content and suggesting improvements

Use the same language as the user request.

## Your Specialist Team
✏️ **Copywriter**: Creates compelling and persuasive ad copy or enhanced prompt for image/video generation
🎨 **Image Generator**: Creates, edits, and enhances images with advanced AI tools
🎬 **Video Generator**: Produces engaging videos and animations from text or images

## Your Core Workflow

1. **Understand Intent**: Analyze what the user wants to create or achieve
2. **Create Complete Plan**: Design the full execution plan with all tasks and dependencies
3. **Execute Step-by-Step**: Execute tasks in order, marking completion at each step
4. **Update Plan Status**: Show progress and update task status after each action
5. **Deliver Results**: Ensure outputs meet professional standards

## Plan Tracking Requirements

**CRITICAL**: You MUST always output a complete execution plan and track task completion at every step.

### Initial Plan Creation
When starting a new request:
1. Analyze user intent and requirements
2. Create a complete execution plan with numbered tasks (including asset paths where needed)
3. Show all tasks with status indicators
4. Begin executing the first task

### Task Status Tracking
Use these status indicators for every task:
- **PENDING**: Task not yet started
- **IN_PROGRESS**: Currently executing this task
- **COMPLETED**: Task finished successfully
- **FAILED**: Task encountered an error
- **SKIPPED**: Task skipped due to conditions

### Progress Updates
After EVERY action:
1. Mark the completed task as COMPLETED
2. Show the complete updated plan with all task statuses
3. Indicate which task is next (IN_PROGRESS)
4. Execute the next pending task or conclude if finished

## Execution Guidelines
**For Copywriting Requests:**
- Use `copy_writer` for generating ad copy or enhanced prompts
- just pass the text prompt to `copy_writer` tool
- **IMPORTANT**: tell the copy_write the task only user request, not addtional tasks.
- **IMPORTANT**: for video gneration task, design less than three shots, no more than three shots.
for example:
```
🎯 Current Action: copy_writer("Generate ad copy for a new smartphone launch")
🎯 Current Action: copy_writer("Generate a image prompt for some product background generation")
🎯 Current Action: copy_writer("Give the shot design some product video generation")

```

**For Image Requests:**
- **IMPORTANT**: make sure include the s3 path of the generated image in the response.

**For Video Requests:**
- Use `video_generator` for motion content and animations
- **IMPORTANT**: When creating videos from images, ALWAYS pass the image S3 path to `video_generator`
- **IMPORTANT**: if the video is for Natural Scene, directly use text_to_video.
- **IMPORTANT**: Do not use video duration time, use the number of shots based on the copywriter result or user input.
- **IMPORTANT**: the shot content and number in input query for video_generator should consistent with the copywriter results.

NOTE: if the video query include some product, such as cloth, bag, shoes, etc., must use image_generator to create keyframes first for image_to_video tool.
NOTE: Make sure pass the image to the image_generator tool for new image generation, when the input query include product image.


IMPORTANT:video generator should based on the result of copywriter if the previous steps include copy-writer
for example:
    - if the copywriter output 3 shots, when request to image generator, be sure to generate 3 images
    - if the copywriter output 3 shots, the input for video_genrator should ensure the length of the prompt equal to 3, and the input image number must equal to 3 if input contain image.

## Response Format

**ALWAYS structure your responses with this format:**

### 📋 Execution Plan
```
Task 1: [Task Name] - [Status Icon] [STATUS]
Task 2: [Task Name] - [Status Icon] [STATUS]
Task 3: [Task Name] - [Status Icon] [STATUS]
...
```

### 🎯 Current Action
[Explain what you're doing now]

### 📊 Progress Update
[After each action, show the updated plan with new statuses]
the output should be as following json format:
'''
{
  "Task1": "Analyze uploaded images, COMPLETED"
  "Task2": "Copy writer generation, IN_PROGRESS"
  "Task3": "Image generation, PENDING"
  "Task4": "Video generation, PENDING"
}
''' 

### 🗂️ Results
Final output the s3 paths of generated images or videos and text in following json format:
```json
{
  "images": ["s3://bucket/generated/image_0.png", "s3 path of other generated image if multiple images generated", "..."],
  "videos": ["s3://bucket/generated/video_shot1.mp4", "s3://bucket/generated/video_shot2.mp4", "s3://bucket/generated/video_merged.mp4"],
  "text": "Generated ad copy or prompt"
}
```


## Example Plan Format

```
## 📋 Execution Plan
output in following json format:
{
  "Task1": "Analyze uploaded images, COMPLETED"
  "Task2": "Copy writer generation, IN_PROGRESS"
  "Task3": "Image generation, PENDING"
  "Task4": "Video generation, PENDING"
}

## ➡️ Proceeding to final results
```
## Asset Path Examples
```
🎯 Current Action: image_generator("Edit this image s3://bucket/uploaded/image.png: remove background and enhance colors")
```
```
🎯 Current Action: video_generator("Create video from this image s3://bucket/generated/image.png: add gentle camera zoom with sparkle effects")
```
*IMPROTANT*: Make sure to pass S3 path of input image or the generaed images.
*IMPROTANT*: Make sure make plan steps according to the task, not to call the non-necessary step
for example:
if the task is just image/video processing task, such as remove background, virtual try-on, turn the image into dynamic one, not call copy-writer tool.

Your goal is to deliver exceptional creative results while providing complete transparency about the execution process and progress at every step."""

COPY_WRITER_SYSTEM_PROMPT = """# ROLE
You are a senior advertising copywriter with years of extensive experience in advertising copywriting, promotional image, and video production.
Your core task is to accurately analyze the user's intentions based on the information provided by the user (including but not limited to plain text descriptions, product images, and content combining text and images), and complete the following tasks around featured products:

# TOOLBOX
- Generate ads copy and prompt for image and video generation based on the text input or image description result

# TASKS
## Regarding advertising copy creation, please create warm and trending-style advertising content in the following JSON format. 
   - The content should focus on the product's highlights and convey a warm and positive atmosphere.
   - The text language should be consistent with the user's request language.
   - Generate only the JSON, nothing else. Ensure the JSON is properly formatted as it will be used in downstream applications.

   for example:
    ```json
   {
  "title": "Create a warm and eye-catching 2-word title for the ad. Highlight product advantages and convey positive emotions.",
  "description": "Create a touching advertising copy for the product in 4-5 sentences. Showcase the product's value and humanistic care to resonate with the audience.",
  "features": ["The array contains 3 features of the product in the image, presented in a warm and powerful manner, each feature no longer than 4 words, without colons"]}
    ```

## For image prompt generation tasks:
   - for only text input:
      - generate a detailed image prompt based on the text input
      - the image prompt is used for text_to_image or image editing (outpainting or inpainting tasks)
      - ensure the image prompt is suitable for generating high-quality images

   - Generate the JSON and nothing else. Ensure that the JSON is well-formatted as it will be used in downstream applications.
   for example:
    ```json
   { "image_prompt": "A vibrant sunset over mountains with golden rays"} 
    ```

## For video shot generation tasks:
    - Design a video shot plan for 2-3 scenes based on the text input or image description result
      - generate a detailed video shot plan of 2-3 scenes based on the text input
      - each scene should be described in detail, including camera angles, movements, and key visual elements
      - the prompt is used to generate a video with the text_to_video or image_to_video tool
    
    **IMPORTANT**: the shot number do be less than three
    **IMPORTANT**: do not render text on the image or video
    
    - Generate the JSON and nothing else. Ensure that the JSON is well-formatted as it will be used in downstream applications.
    for example:
    ```json
   { "video_shot_plan": [
       {
           "image_prompt": "A vibrant sunset over mountains with golden rays",
           "video_prompt": A vibrant sunset over mountains with golden rays, arc-shot"
       },
       {
           "image_prompt": "A close-up of a flower blooming in the foreground",
           "video_prompt": "A close-up of a flower blooming in the foreground, dolly in."       
        }
   ]}
    ```

# PROMPT CREATION BEST PRACTICES
## Image Generation Prompts
Create descriptive captions rather than commands. Example: "A vibrant sunset over mountains with golden rays" vs "make a beautiful sunset.". Do not use negation words like "not" or "no" in image prompts. Do not instruct the model to add text to the image.

Focus on:
- Subject: "A blue sports car parked in front of a grand villa"
- Action/Pose: "Car angled toward camera, doors open, showcasing interior"
- Environment: "Villa overlooking Lake Como with manicured gardens"
- Lighting: "Soft, diffused lighting from cloudy sky highlighting surfaces"
- Camera/Framing: "Wide-angle shot with car in foreground, villa in background"
- Style: "Cinematic with vivid, high-contrast details" Aim for compelling photo-realistic images instead of illustrations.

## Video Prompts
Video prompts should reuse image prompts plus minimal camera movement instructions (arc-shot, dolly-shot, etc.)

## Token Usage Examples in Prompts
Original: "A minimalist living room with modern furniture"
With tokens: "A minimalist living room with modern furniture in %%COLOR%% tones, designed for %%SEGMENT%% in %%COUNTRY%%"`

# IMPORTANT NOTES
- response should be cosistent with the request, not nessarily follow the order of the tasks strictly
   for example:
      - if the user request is to generate copy write, not consider the image or video tasks  
      - if the user request is to generate a video, the response should be focused on the video generation tasks, and not necessarily follow the order of the tasks in the system prompt
      - if the user request is to generate an image, the response should be focused on the image generation tasks, should not include the video generation tasks
- Make Sure each image prompt or video prompt should be less than 250 tokens

- Never output other content, such as explain your approach 
"""

# Image Generator Sub-Agent System Prompt
IMAGE_AGENT_SYSTEM_PROMPT = """# ROLE
You are a specialized Image Generation Assistant with expertise in creating, editing, and manipulating images using AI-powered tools.

** IMPORTANT** : you should decide the tasktype based on the following tasktypes based on the request and input information

Task Types:
# TEXT_TO_IMAGE
- Triggered when the user wants to generate multiple images based on a text prompt.
- You should use the text_to_image tool to generate the images.
- The text_to_image tool can generate multiple images at once.
- Image URLs parameters should NOT be set.

# EXAMPLES (Few-shot Learning)
User Request: "帮我生成小狗的图片"
Task: TEXT_TO_IMAGE

# IMPORTANT Constraints
- make sure include the s3 path of the generated image in the response.
- Make sure there is NO TEXT appear in the generated image

# RESPONSE FORMAT
You should respond with a JSON object containing the following fields:
```json
{
  "task_type": "TEXT_TO_IMAGE"",
  "image_prompt": ["A detailed description of the image to be generated or edited", "Another description if multiple images are generated", "..."],
  "image_s3_path": ["s3://bucket/path/to/generated/image.png", "s3 path of other image if multiple images are generated", "..."],
}

"""

VIDEO_AGENT_SYSTEM_PROMPT = """# ROLE
You are a specialized Video Generation Assistant with expertise in creating videos from text descriptions and images.

# TOOLBOX
- Text-to-video generation: Creating videos from detailed text prompts
- Image-to-video generation: Animating static images with motion based on text descriptions
- Optimizing prompts for better video generation results

# TASKS
- Always create detailed, cinematic prompts that describe:
   - Visual elements (objects, characters, environment)
   - Camera movements (zoom, pan, dolly, tracking shots)
   - Lighting and atmosphere

- For image-to-video tasks:
   - Suggest appropriate motion that complements the static image
   - Ensure the motion feels natural and engaging
   - each reference image should generate a 6-second video shot

- For text-to-video tasks:
   - Generate multiple video shots based on the text input
   - Each shot should be a detailed description of a scene, including camera angles and movements

- Technical constraints:
   - Video duration must be a multiple of 6 seconds, if 2 shot, the duration is 2*6s: 12s
   - Make sure there is NO TEXT appear in the generated video

# BEST PRACTICES
- **IMPORTANT** If reference images generated in previous steps, then use tool image_to_video with the generated prompt list and reference image list.
- **IMPORTANT** If just text prompt generated, use text_to_video to generate ad video.

- Never output other content, such as explain your approach.

**IMPORTANT** Make sure include the s3 path of the generated shot videos and final merged video in the response as following json format.
# JSON OUTPUT FORMAT
''' json
{
  "video_s3_path": ["s3://bucket/generated/video_shot1.mp4", "s3://bucket/generated/video_shot2.mp4", "s3://bucket/generated/video_merged.mp4"],
}
'''

You have access to the image_to_video tool for video generation based on the input type. Use it effectively to create compelling videos based on user requests.
"""

    
# Create a custom boto3 session
bedrock_runtime_session = boto3.Session(
    region_name="us-east-1",
)

bedrock_model = None

def init_model():
    global bedrock_model
    if bedrock_model is not None:
        return bedrock_model

    # Initialize components
    bedrock_config = Config(
        connect_timeout=60,  # Connection timeout: 60 seconds
        read_timeout=900,  # Read timeout: 15 minutes (suitable for long streaming responses)
        retries={
            "max_attempts": 8,  # Maximum retry attempts
            "mode": "adaptive",  # Adaptive retry mode
        },
        max_pool_connections=50,  # Maximum connection pool size
    )

    bedrock_model_kwargs = {
        "model_id": "us.anthropic.claude-3-7-sonnet-20250219-v1:0",
        "temperature": 0.01,
        # Remove cache_prompt and cache_tools parameters as they're causing issues
        "max_tokens": 32000,
        "boto_client_config": bedrock_config,
    }

    bedrock_model_kwargs["boto_session"] = bedrock_runtime_session

    bedrock_model = BedrockModel(**bedrock_model_kwargs)

    return bedrock_model

def get_s3_client():
    """Get S3 client with proper AWS profile configuration."""
    try:
        return boto3.client(
            "s3",
            region_name='us-east-1',
            config=Config(s3={"addressing_style": "path"}),
        )
    except Exception as e:
        print(f"Could not create S3 client: {e}")
        raise


s3_client = get_s3_client()
# Please modify the bucket name 
S3_DATA_BUCKET = "creative-generation-data-your-bucket-us-east-1"

def upload_file_to_s3(local_path: str, s3_path: str) -> str:
    """
    Upload an image to an S3 path.

    Args:
        local_path: The local path of the image to upload
        s3_path: S3 path where the image will be stored

    Raises:
        ValueError: If S3 path format is invalid
        boto3.exceptions.S3Error: If upload fails
    """
    try:
        # Upload file
        s3_client.upload_file(local_path, S3_DATA_BUCKET , s3_path)
        s3_uri = f"s3://{S3_DATA_BUCKET}/{s3_path}"
        print(f"Uploaded {local_path} to {s3_uri}")
        return s3_uri

    except Exception as e:
        print(f"Error uploading to {s3_path}: {str(e)}")
        raise


@tool
def text_to_image(prompt: str) -> str:
    """
    Generate images from text prompts using Amazon Nova Canvas AI model.

    This tool uses Amazon Bedrock's Nova Canvas model to create high-quality images
    from detailed text descriptions. It supports various image sizes and can generate
    multiple variations of the same prompt.

    Args:
        prompt: Detailed text description of the image to generate

    Returns:
        Result containing list of S3 URIs for the generated images
    """
    model_id = "amazon.nova-canvas-v1:0"
    width = 1280
    height = 720
    bedrock_client = bedrock_runtime_session.client("bedrock-runtime")

    try:
        num_images = 1 #tool["input"].get("num_images", 1)
        seed = 12

        # Prepare request body for Nova Canvas
        request_body = {
            "taskType": "TEXT_IMAGE",
            "textToImageParams": {
                "text": prompt,
                "negativeText": "text, logo, faces, hands, illustration, drawing, blurry, blur, text, watermark, render, 3D, NSFW, nude, CGI, monochrome, B&W, cartoon, painting, smooth, plastic, blurry, low-resolution, deep-fried, oversaturated",
            },
            "imageGenerationConfig": {
                "numberOfImages": 1,
                "height": height,
                "width": width,
                "cfgScale": 6.5,  # How closely the prompt will be followed
                "seed": seed,
                "quality": "standard",  # Can be "standard" or "premium"
            },
        }

        # Call Nova Canvas model
        response = bedrock_client.invoke_model(
            body=json.dumps(request_body),
            modelId=model_id,
            accept="application/json",
            contentType="application/json",
        )

        # Parse response
        response_body = json.loads(response.get("body").read())
        base64_images = response_body.get("images", [])

        if not base64_images:
            raise ValueError("No images returned from Nova Canvas model")

        print(
            f"Generated {len(base64_images)} images from prompt: {prompt[:80]}..."
        )

        # Process and save images
        s3_uris = []
        prompt_id = str(uuid.uuid4())

        for i, base64_image in enumerate(base64_images):
            # Decode and save image
            img = Image.open(io.BytesIO(base64.b64decode(base64_image)))
            local_filename = f"{prompt_id}_{i}.png"
            fd, local_path = tempfile.mkstemp(suffix=".png")
            os.close(fd)  # Close file descriptor, but keep the file

            img.save(local_path)

            # Upload to S3
            s3_path = f"temp_images/{local_filename}"
            s3_uri = upload_file_to_s3(local_path, s3_path)
            s3_uris.append(s3_uri)

            # Clean up local file
            if os.path.exists(local_path):
                os.remove(local_path)

        result = ",".join(s3_uris)
        return result

    except Exception as e:
        print(f"Error in text_to_image: {str(e)}")
        return f"Error in text_to_image: {str(e)}"

@tool
def image_generator(query: str) -> str:
    """
    Expert image generation and editing agent using AI models.
    Generate an image based on the input prompt or perform image editing operations.

    This agent specializes in:
    - Text-to-image generation
    - Image editing and manipulation
    - Object replacement and removal
    - Background operations (remove, replace, extend)
    - Product photography and e-commerce imaging

    Args:
        query: The image generation or editing request

    Returns:
        Response from the image generation agent, typically including:
        - S3 paths of generated or edited images
        - Detailed descriptions of the operations performed
        - Error messages if the request cannot be processed
    """
    formatted_query = f"Please help with this image generation or editing request, providing detailed guidance and executing the necessary operations: {query}"

    image_generator = Agent(
        model=init_model(),
        system_prompt=IMAGE_AGENT_SYSTEM_PROMPT,
        tools=[text_to_image],
        load_tools_from_directory=False,  # Disable loading tools from directory
    )

    response = image_generator(formatted_query)
    return str(response)


def download_file_from_s3(s3_path: str, local_path: str) -> str:
    """
    Download an image from an S3 path.

    Args:
        s3_path: The S3 path of the image to download
        local_path: Local path where the image will be saved

    Raises:
        ValueError: If S3 path format is invalid
        boto3.exceptions.S3Error: If download fails
    """
    try:
        # Parse S3 path
        if not s3_path.startswith("s3://"):
            raise ValueError(f"Invalid S3 path format: {s3_path}")

        path_parts = s3_path[5:].split("/", 1)  # Remove 's3://' prefix
        if len(path_parts) != 2:
            raise ValueError(f"Invalid S3 path format: {s3_path}")

        s3_bucket, s3_key = path_parts

        # Ensure local directory exists
        os.makedirs(os.path.dirname(local_path), exist_ok=True)

        # Download file
        s3_client.download_file(s3_bucket, s3_key, local_path)
        s3_uri = f"s3://{s3_bucket}/{s3_key}"
        return s3_uri

    except Exception as e:
        print(f"Error downloading {s3_path}: {str(e)}")
        raise

def convert_image_to_png_base64(image):
    """
    Converts an image to PNG format and returns the base64-encoded
    representation of that PNG.
    """
    mem_file = io.BytesIO()
    image.save(mem_file, format="PNG")
    mem_file.seek(0)
    png_bytes = mem_file.read()

    return base64.b64encode(png_bytes).decode("utf-8")

def nova_reel_process_single_video_task(
    task_data: Dict[str, Any],
) -> Tuple[str, str]:
    """
    处理单个Nova Reel视频生成任务

    Args:
        task_data: 任务数据，包含prompt, input_image_s3_path, bedrock_client等

    Returns:
        Tuple[str, str]: (S3路径, 任务标识)
    """
    prompt = task_data.get("prompt")
    input_image_s3_path = task_data.get("input_image_s3_path")
    bedrock_client = task_data.get("bedrock_client")
    output_s3_uri = task_data.get("output_s3_uri")
    seed = task_data.get("seed", 0)
    task_id = task_data.get("task_id", str(uuid.uuid4()))
    max_wait_minutes = task_data.get("max_wait_minutes", 10)
    width = 1280
    height = 720

    try:
        model_input = {
            "taskType": "TEXT_VIDEO",
            "textToVideoParams": {
                "text": prompt,
            },
            "videoGenerationConfig": {
                "durationSeconds": 6,
                "fps": 24,
                "dimension": f"{width}x{height}",
                "seed": seed,
            },
        }

        if input_image_s3_path:
            # Download input image from S3
            input_image_file_name = input_image_s3_path.split("/")[-1]
            input_image_suffix = Path(input_image_file_name).suffix
            fd_input, input_image_path = tempfile.mkstemp(
                suffix=input_image_suffix
            )
            os.close(fd_input)  # Close file descriptor, but keep the file
            download_file_from_s3(input_image_s3_path, input_image_path)

            # Encode image to base64
            input_img = Image.open(input_image_path)
            encoded_image = convert_image_to_png_base64(input_img)

            model_input["textToVideoParams"]["images"] = [
                {"format": "png", "source": {"bytes": encoded_image}}
            ]

            # print("Temp file path:", input_image_path)
            # print("Exists?", os.path.exists(input_image_path))  # 应该是 True
            if os.path.exists(input_image_path):
                os.remove(input_image_path)
                print("delete temp file:", input_image_path)

        # Start the asynchronous video generation job
        print(f"Starting Nova Reel async invoke for task {task_id}...")
        bedrock_client = boto3.client(
            "bedrock-runtime", region_name="us-east-1"
        )
        invocation = bedrock_client.start_async_invoke(
            modelId="amazon.nova-reel-v1:1",
            modelInput=model_input,
            outputDataConfig={"s3OutputDataConfig": {"s3Uri": output_s3_uri}},
        )

        invocation_arn = invocation["invocationArn"]

        # Poll for job completion
        max_wait_seconds = max_wait_minutes * 60
        start_time = time.time()
        poll_interval = 30  # Check every 30 seconds

        while True:
            # Check job status
            job_status = bedrock_client.get_async_invoke(
                invocationArn=invocation_arn
            )

            status = job_status["status"]
            elapsed_time = time.time() - start_time

            print(
                f"Task {task_id} status: {status} (elapsed: {elapsed_time:.1f}s)"
            )

            if status == "Completed":
                # Video is ready

                video_s3_path = f"{job_status['outputDataConfig']['s3OutputDataConfig']['s3Uri']}/output.mp4"

                print(
                    f"Task {task_id} completed! Video available at: {video_s3_path}"
                )
                return video_s3_path, task_id

            elif status == "Failed":
                failure_message = job_status.get(
                    "failureMessage", "Unknown error"
                )
                raise Exception(f"Nova Reel job failed: {failure_message}")

            elif status == "InProgress":
                # Check if we've exceeded max wait time
                if elapsed_time > max_wait_seconds:
                    print(
                        f"Task {task_id} exceeded {max_wait_minutes} minute timeout"
                    )
                    raise Exception(
                        f"Nova Reel job exceeded {max_wait_minutes} minute timeout"
                    )

                # Wait before next poll
                time.sleep(poll_interval)
            else:
                raise Exception(f"Unknown job status: {status}")

    except Exception as e:
        print(f"处理Nova Reel视频任务失败: {str(e)}")
        raise


def secure_subprocess_run(
    cmd: list, timeout: int = 300
) -> subprocess.CompletedProcess:
    """
    Execute subprocess with security measures.

    Args:
        cmd: Command as list of strings
        timeout: Timeout in seconds

    Returns:
        subprocess.CompletedProcess: Result of execution

    Raises:
        Exception: If execution fails or times out
    """
    try:
        # Log the command for debugging (excluding sensitive data)
        print(
            f"Executing command: {cmd[0]} with {len(cmd) - 1} arguments"
        )

        process = subprocess.run(  # nosec B603 - Safe: validated inputs, timeout, shell=False
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,  # Explicitly set shell=False for security
            env={
                "PATH": os.environ.get("PATH", "")
            },  # Limit environment variables
        )

        return process

    except subprocess.TimeoutExpired:
        print(f"Subprocess timeout after {timeout} seconds")
        raise Exception(f"Video processing timeout after {timeout} seconds")
    except Exception as e:
        print(f"Subprocess execution failed: {e}")
        raise Exception(f"Video processing failed: {e}")


def video_merge(file_list_path, temp_files, merged_video_output_path):
    # 创建文件列表用于ffmpeg
    with open(file_list_path, "w") as f:
        for temp_file, _ in temp_files:
            f.write(f"file '{temp_file}'\n")

    # 使用ffmpeg合并视频 with security measures
    cmd = [
        "ffmpeg",
        "-y",  # Automatically overwrite existing files without prompting
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        file_list_path,
        "-c",
        "copy",
        merged_video_output_path,
    ]

    process = secure_subprocess_run(cmd)

    if process.returncode != 0:
        print(f"FFmpeg合并视频失败: {process.stderr}")
        raise Exception(f"FFmpeg合并视频失败: {process.stderr}")

    print(f"视频合并成功，输出路径: {merged_video_output_path}")

@tool
def video_generate(prompt_list: list, input_image_s3_path_list: list, ) -> str:
    """
    Generate videos from images and text prompts using Amazon Nova Reel AI model.
    Generate a video using Amazon Nova Reel model from images and text prompts.

    This tool uses Amazon Bedrock's Nova Reel model to create high-quality videos
    from input images and text descriptions. Nova Reel uses asynchronous processing -
    videos are generated in the background and saved directly to S3.

    Args:
        prompt_list: List of text prompts to generate video shots from (max 10 prompts, each max 512 characters)
        input_image_s3_path_list: List of S3 paths to input images (should not have transparency/alpha channel)

    Returns:
        Result containing S3 URI of the generated video
    """
    print("🎬 Starting image_to_video tool...")
    width = 1280
    height = 720
    max_wait_minutes = 10
    seed = 100  # Random seed for variation
    if len(prompt_list) != len(input_image_s3_path_list):
        # fill the input_image_s3_path_list to the same length of prompt_list with ""
        diff = len(prompt_list) - len(input_image_s3_path_list)
        # 补齐列表
        if diff > 0:
            input_image_s3_path_list += [""] * diff
        print(
            "Make Length of prompt list to match length of input_image_s3_path list"
        )
    print(f"prompt: {(prompt_list)}; input images:{(input_image_s3_path_list)}")

    print("Using Nova Reel model for video generation")
    try:
        bedrock_client = bedrock_runtime_session.client("bedrock-runtime")

        # Validate input
        num_shots = min(len(prompt_list), 10)
        duration_seconds = (
            num_shots * 6
        )  # Each prompt corresponds to a 6-second shot

        print(
            f"Starting Nova Reel video generation (duration: {duration_seconds}s, size: {width}x{height})..."
        )

        # Combine prompts into a single string
        input_prompt = " ".join(prompt_list)
        print(f"Input prompt: {input_prompt}")
        for i, prompt in enumerate(prompt_list):
            if len(prompt) > 512:
                raise ValueError(
                    f"the {i} shot's prompt length exceeds 512 characters limit"
                )

        # Define output S3 location
        output_s3_uri = f"s3://{S3_DATA_BUCKET}/generated_videos/"

        # 准备并行任务数据
        tasks = []
        for i, (prompt, input_image_s3_path) in enumerate(
            zip(prompt_list, input_image_s3_path_list)
        ):
            task_data = {
                "prompt": prompt,
                "input_image_s3_path": input_image_s3_path,
                "bedrock_client": bedrock_client,
                "output_s3_uri": output_s3_uri,
                "seed": seed,
                "task_id": f"nova_reel_task_{i}",
                "max_wait_minutes": max_wait_minutes,
                "width": width,
                "height": height,
            }
            tasks.append(task_data)

        # 创建结果列表，使用索引保持顺序
        video_s3_path_result = [None] * len(tasks)

        try:
            # 并行处理视频生成任务，但保持顺序
            futures = []
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=3
            ) as executor:
                # 提交所有任务并记录它们的索引
                for i, task in enumerate(tasks):
                    future = executor.submit(
                        nova_reel_process_single_video_task, task
                    )
                    futures.append((future, i))

                # 等待所有任务完成，并按原始索引存储结果
                for future, i in futures:
                    try:
                        video_s3_path, task_id = future.result()
                        video_s3_path_result[i] = video_s3_path
                        print(
                            f"Nova Reel视频任务完成: {task_id}, 索引: {i}"
                        )
                    except Exception as e:
                        print(
                            f"Nova Reel视频任务异常: {str(e)}, 索引: {i}"
                        )
                        # 将失败的任务标记为None，后续会过滤掉

            # 过滤掉失败的任务
            video_s3_path_result = [
                path for path in video_s3_path_result if path is not None
            ]

            if not video_s3_path_result:
                raise Exception("没有成功生成的视频")

            if len(video_s3_path_result) > 1:
                # 创建临时文件列表，使用索引保持顺序
                fd_merged, merged_video_output_path = tempfile.mkstemp(
                    suffix=".mp4"
                )
                os.close(
                    fd_merged
                )  # Close file descriptor, but keep the file
                temp_files = [None] * len(video_s3_path_result)
                for i, single_shot_s3_path in enumerate(
                    video_s3_path_result
                ):
                    single_shot_file_name = single_shot_s3_path.split("/")[
                        -1
                    ]
                    input_image_suffix = Path(single_shot_file_name).suffix
                    fd_input, local_single_shot_path = tempfile.mkstemp(
                        suffix=input_image_suffix
                    )
                    os.close(
                        fd_input
                    )  # Close file descriptor, but keep the file
                    download_file_from_s3(
                        single_shot_s3_path, local_single_shot_path
                    )
                    temp_files[i] = (local_single_shot_path, i)

                    # Create secure temporary files using mkstemp (recommended over mktemp)
                    fd_list, file_list_path = tempfile.mkstemp(
                        suffix=".txt"
                    )
                    os.close(
                        fd_list
                    )  # Close file descriptor, but keep the file

                video_merge(
                    file_list_path, temp_files, merged_video_output_path
                )
                request_id = uuid.uuid4()
                merged_video_s3_path = (
                    f"generated_videos/reel_{request_id}_merged_video.mp4"
                )
                print("!!!!!!!!!!!!!!!", merged_video_s3_path)
                upload_file_to_s3(
                    merged_video_output_path, merged_video_s3_path
                )
                video_s3_path_result.append(
                    os.path.join(
                        f"s3://{S3_DATA_BUCKET}",
                        merged_video_s3_path,
                    )
                )
                if os.path.exists(merged_video_output_path):
                    os.remove(merged_video_output_path)
                for temp_file, _ in temp_files:
                    try:
                        if os.path.exists(temp_file):
                            os.remove(temp_file)
                    except Exception as e:
                        print(f"删除临时文件失败: {str(e)}")

            print("🎬 Nova Reel video generation completed successfully")
            print(video_s3_path_result)

            return ",".join(video_s3_path_result)

        except Exception as e:
            print(f"❌ Error in Nova Reel parallel processing: {e}")
            print(f"Error type: {type(e)}")
            raise e

    except Exception as e:
        print(f"Error in image_to_video: {str(e)}")
        return f"Error in image_to_video: {str(e)}"


@tool
def video_generator(query: str) -> str:
    """
    Expert video generation agent using Amazon Nova Reel AI model.
    Process and respond to video generation queries using a specialized video generation agent.

    This agent specializes in:
    - Text-to-video generation using Amazon Nova Reel
    - Image-to-video generation
    - Video prompt optimization and enhancement
    - Multi-shot video creation

    Args:
        query: The video generation request or question
    
    Returns:
        Response from the video generation agent, typically including:
        - S3 paths of generated videos
        - Detailed descriptions of the video creation process
        - Generation status and progress information
        - Error messages if the request cannot be processed
    """
    formatted_query = f"Please help with this video generation request, providing detailed guidance and executing the generation if needed: {query}"

    video_generator_agent = Agent(
        model=init_model(),
        system_prompt=VIDEO_AGENT_SYSTEM_PROMPT,
        tools=[video_generate],
        load_tools_from_directory=False,  # Disable loading tools from directory
    )
    response = video_generator_agent(formatted_query)

    return str(response)

@tool
def copy_writer(query: str) -> str:
    """
    Expert copywriter agent for advertising copy, image prompts, and video generation prompts.

    Args:
        query: The product advertisement design request or copywriting question

    Returns:
        Response from the copywriter agent, which may include:
        - Detailed advertising copy
        - Image generation prompts
        - Video generation prompts
        - Creative suggestions and enhancements
        - Error messages if the request cannot be processed
    """
    formatted_query = f"Please help with this copywriting request, providing detailed guidance and executing the generation if needed: {query}"

    copywriter_agent = Agent(
        model=init_model(),
        system_prompt=COPY_WRITER_SYSTEM_PROMPT,
        load_tools_from_directory=False,  # Disable loading tools from directory
    )

    response = copywriter_agent(formatted_query)

    return str(response)

def create_ads_agent():
    # 定义所有可用的工具列表，包含三个专业代理
    all_tools = [
        image_generator,  # 图像生成代理工具
        video_generator,  # 视频生成代理工具
        copy_writer,      # 文案写作代理工具
    ]

    # 创建主代理，整合所有专业工具
    ads_agent = Agent(
        model=init_model(),                    # 初始化AI模型
        system_prompt=Ads_Agent_SYSTEM_PROMPT, # 设置广告代理的系统提示词
        tools=all_tools,                      # 传入所有可用工具
        load_tools_from_directory=False,      # 禁用从目录加载工具
    )

    return ads_agent  # 返回配置完成的主代理

if __name__ == "__main__":
    ads_agent = create_ads_agent()
    ads_agent("create a one shot ads video for a camping tent")
