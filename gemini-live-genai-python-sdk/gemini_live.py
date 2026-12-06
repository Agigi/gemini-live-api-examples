import asyncio
import inspect
import logging
import traceback

logger = logging.getLogger(__name__)
from google import genai
from google.genai import types

class GeminiLive:
    """
    Handles the interaction with the Gemini Live API.
    """
    def __init__(self, api_key, model, input_sample_rate, tools=None, tool_mapping=None, enable_thinking=False, thinking_level=None, proactive_video=False):
        """
        Initializes the GeminiLive client.

        Args:
            api_key (str): The Gemini API Key.
            model (str): The model name to use.
            input_sample_rate (int): The sample rate for audio input.
            tools (list, optional): List of tools to enable. Defaults to None.
            tool_mapping (dict, optional): Mapping of tool names to functions. Defaults to None.
            enable_thinking (bool, optional): Whether to send a thinking_config. Defaults to False.
            thinking_level (str, optional): Thinking level (MINIMAL, LOW, MEDIUM, HIGH). Defaults to None.
            proactive_video (bool, optional): Whether to enable proactive video responses. Defaults to False.
        """
        self.api_key = api_key
        self.model = model
        self.input_sample_rate = input_sample_rate
        self.client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self.tools = tools or []
        self.tool_mapping = tool_mapping or {}
        self.enable_thinking = enable_thinking
        self.thinking_level = thinking_level
        self.proactive_video = proactive_video

    async def start_session(
        self,
        audio_input_queue,
        video_input_queue,
        text_input_queue,
        audio_output_callback,
        audio_interrupt_callback=None,
        client_content_queue=None,
    ):
        thinking_upper = (self.thinking_level or "").upper()
        is_deep_thinking = thinking_upper in ("LOW", "MEDIUM", "HIGH")

        config_kwargs = {
            "response_modalities": [types.Modality.AUDIO],
            "speech_config": types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Fola"
                    )
                )
            ),
            "system_instruction": types.Content(parts=[types.Part(text="You are a helpful AI assistant. Keep your responses concise. Speak in a friendly Irish accent. You can see the user's camera or screen which is shared as realtime input images with you.")]),
            "input_audio_transcription": types.AudioTranscriptionConfig(),
            "output_audio_transcription": types.AudioTranscriptionConfig(),
            "realtime_input_config": types.RealtimeInputConfig(
                turn_coverage="TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO",
            ),
            "tools": self.tools,
        }

        if is_deep_thinking or (self.enable_thinking and thinking_upper and thinking_upper != "MINIMAL"):
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=thinking_upper)

        if self.proactive_video:
            config_kwargs["proactivity"] = types.ProactivityConfig(proactive_video=True)

        config = types.LiveConnectConfig(**config_kwargs)
        
        logger.info(f"Connecting to Gemini Live with model={self.model}")
        try:
          async with self.client.aio.live.connect(model=self.model, config=config) as session:
            logger.info("Gemini Live session opened successfully")
            
            async def send_audio():
                try:
                    while True:
                        chunk = await audio_input_queue.get()
                        await session.send_realtime_input(
                            audio=types.Blob(data=chunk, mime_type=f"audio/pcm;rate={self.input_sample_rate}")
                        )
                except asyncio.CancelledError:
                    logger.debug("send_audio task cancelled")
                except Exception as e:
                    logger.error(f"send_audio error: {e}\n{traceback.format_exc()}")

            async def send_video():
                try:
                    while True:
                        chunk = await video_input_queue.get()
                        logger.info(f"Sending video frame to Gemini: {len(chunk)} bytes")
                        await session.send_realtime_input(
                            video=types.Blob(data=chunk, mime_type="image/jpeg")
                        )
                except asyncio.CancelledError:
                    logger.debug("send_video task cancelled")
                except Exception as e:
                    logger.error(f"send_video error: {e}\n{traceback.format_exc()}")

            async def send_text():
                try:
                    while True:
                        text = await text_input_queue.get()
                        logger.info(f"Sending text to Gemini: {text}")
                        await session.send_realtime_input(text=text)
                except asyncio.CancelledError:
                    logger.debug("send_text task cancelled")
                except Exception as e:
                    logger.error(f"send_text error: {e}\n{traceback.format_exc()}")

            async def send_client_content():
                if not client_content_queue:
                    return
                try:
                    while True:
                        payload = await client_content_queue.get()
                        text = payload.get("text", "")
                        turn_complete = payload.get("turn_complete", True)
                        logger.info(f"Sending clientContent to Gemini (turn_complete={turn_complete}): {text}")
                        turns = [types.Content(role="user", parts=[types.Part.from_text(text=text)])]
                        await session.send_client_content(turns=turns, turn_complete=turn_complete)
                except asyncio.CancelledError:
                    logger.debug("send_client_content task cancelled")
                except Exception as e:
                    logger.error(f"send_client_content error: {e}\n{traceback.format_exc()}")

            event_queue = asyncio.Queue()

            async def receive_loop():
                try:
                    while True:
                        async for response in session.receive():
                            logger.debug(f"Received response from Gemini: {response}")
                            
                            # Log the raw response type for debugging
                            if response.go_away:
                                logger.warning(f"Received GoAway from Gemini: {response.go_away}")
                            if response.session_resumption_update:
                                logger.info(f"Session resumption update: {response.session_resumption_update}")
                            
                            server_content = response.server_content
                            tool_call = response.tool_call
                            incoming_calls = []

                            # DEBUG: log raw tool-related payloads (audio bytes are excluded)
                            _has_part_fc = bool(
                                server_content and server_content.model_turn and any(
                                    getattr(p, "function_call", None) for p in (server_content.model_turn.parts or [])
                                )
                            )
                            if tool_call or _has_part_fc:
                                logger.debug(
                                    "RAW tool-related response: "
                                    + response.model_dump_json(exclude_none=True, exclude={"server_content": {"model_turn": {"parts": {"__all__": {"inline_data"}}}}})
                                )
                            if tool_call and tool_call.function_calls:
                                incoming_calls.extend(tool_call.function_calls)

                            if server_content:
                                if server_content.model_turn:
                                    for part in server_content.model_turn.parts:
                                        if part.inline_data:
                                            if inspect.iscoroutinefunction(audio_output_callback):
                                                await audio_output_callback(part.inline_data.data)
                                            else:
                                                audio_output_callback(part.inline_data.data)
                                        elif getattr(part, "function_call", None):
                                            fc = part.function_call
                                            if not any(getattr(c, "id", None) == fc.id for c in incoming_calls if getattr(c, "id", None)):
                                                logger.info(f"Discovered function_call in model_turn.parts: {fc.name}")
                                                incoming_calls.append(fc)
                                
                                if server_content.input_transcription and server_content.input_transcription.text:
                                    await event_queue.put({"type": "user", "text": server_content.input_transcription.text})
                                
                                if server_content.output_transcription and server_content.output_transcription.text:
                                    await event_queue.put({"type": "gemini", "text": server_content.output_transcription.text})
                                
                                if server_content.interaction_status:
                                    status_val = server_content.interaction_status
                                    status_str = status_val.name if hasattr(status_val, 'name') else str(status_val)
                                    logger.debug(f"Interaction status: {status_str}")
                                    await event_queue.put({"type": "interaction_status", "status": status_str})

                                if server_content.turn_complete:
                                    await event_queue.put({"type": "turn_complete"})
                                
                                if server_content.interrupted:
                                    if audio_interrupt_callback:
                                        if inspect.iscoroutinefunction(audio_interrupt_callback):
                                            await audio_interrupt_callback()
                                        else:
                                            audio_interrupt_callback()
                                    await event_queue.put({"type": "interrupted"})

                            if incoming_calls:
                                async def execute_single_tool(fc):
                                    func_name = fc.name
                                    args = fc.args or {}
                                    scheduling = None
                                    
                                    if func_name in self.tool_mapping:
                                        try:
                                            tool_entry = self.tool_mapping[func_name]
                                            if isinstance(tool_entry, dict):
                                                tool_func = tool_entry.get("handler")
                                                scheduling = tool_entry.get("scheduling")
                                            else:
                                                tool_func = tool_entry
                                            
                                            if inspect.iscoroutinefunction(tool_func):
                                                result = await tool_func(**args)
                                            else:
                                                loop = asyncio.get_running_loop()
                                                result = await loop.run_in_executor(None, lambda: tool_func(**args))

                                            # Support returned dict overriding scheduling or result format
                                            if isinstance(result, dict) and "scheduling" in result and "result" in result:
                                                scheduling = result.get("scheduling", scheduling)
                                                result = result.get("result")
                                        except Exception as e:
                                            result = f"Error: {e}"
                                    else:
                                        result = f"Error: Tool '{func_name}' not registered"

                                    # LOW/MEDIUM/HIGH background reasoning mode does not allow scheduling hints
                                    effective_scheduling = scheduling if (scheduling and not is_deep_thinking) else None
                                    resp_kwargs = {
                                        "name": func_name,
                                        "id": fc.id,
                                        "response": result if isinstance(result, dict) else {"result": result}
                                    }
                                    if effective_scheduling:
                                        resp_kwargs["scheduling"] = effective_scheduling

                                    resp = types.FunctionResponse(**resp_kwargs)
                                    await event_queue.put({
                                        "type": "tool_call",
                                        "name": func_name,
                                        "args": args,
                                        "result": result,
                                        "scheduling": effective_scheduling
                                    })
                                    return resp

                                # Concurrently execute all tool calls
                                function_responses = await asyncio.gather(
                                    *(execute_single_tool(fc) for fc in incoming_calls)
                                )
                                await session.send_tool_response(function_responses=list(function_responses))
                        
                        # session.receive() iterator ended (e.g. after turn_complete) — re-enter to keep listening
                        logger.debug("Gemini receive iterator completed, re-entering receive loop")

                except asyncio.CancelledError:
                    logger.debug("receive_loop task cancelled")
                except Exception as e:
                    logger.error(f"receive_loop error: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                    await event_queue.put({"type": "error", "error": f"{type(e).__name__}: {e}"})
                finally:
                    logger.info("receive_loop exiting")
                    await event_queue.put(None)

            send_audio_task = asyncio.create_task(send_audio())
            send_video_task = asyncio.create_task(send_video())
            send_text_task = asyncio.create_task(send_text())
            send_client_content_task = asyncio.create_task(send_client_content())
            receive_task = asyncio.create_task(receive_loop())

            try:
                while True:
                    event = await event_queue.get()
                    if event is None:
                        break
                    if isinstance(event, dict) and event.get("type") == "error":
                        # Just yield the error event, don't raise to keep the stream alive if possible or let caller handle
                        yield event
                        break 
                    yield event
            finally:
                logger.info("Cleaning up Gemini Live session tasks")
                send_audio_task.cancel()
                send_video_task.cancel()
                send_text_task.cancel()
                send_client_content_task.cancel()
                receive_task.cancel()
        except Exception as e:
            logger.error(f"Gemini Live session error: {type(e).__name__}: {e}\n{traceback.format_exc()}")
            raise
        finally:
            logger.info("Gemini Live session closed")
