"""Dedicated local speech thread so keyboard feedback never waits for recognition."""
import queue
import threading
import time
import sys

class KeyboardSpeech:
    def __init__(self):
        self.narration_interrupt=threading.Event();self.ctrl_down=False;self.ai=None
        self.queue=queue.Queue();self.settings=('',0,100,None,0);self.problem=None;self.active=False;self.paused=False;self.quiet_until=0
        self.thread=threading.Thread(target=self.run,name='Immediate keyboard speech',daemon=True);self.thread.start()
    def configure(self,voice_id,rate,volume,espeak=None,pitch=0,ai=None,capital_letters='do nothing'):
        self.capital_letters=capital_letters;self.settings=(voice_id,rate,volume,espeak,pitch);self.ai=ai
    def speak(self,text):
        if text:
            self.interrupt()
            self.requested_at=time.monotonic()
            self.narration_interrupt.set();self.active=True;self.queue.put(text)
    def preview(self,text,settings):
        """One utterance with staged settings; saved speech is untouched."""
        self.interrupt();self.narration_interrupt.set();self.active=True
        self.queue.put(('preview',str(text),settings))
    def busy(self):return (self.active and not getattr(self,'paused',False)) or time.monotonic()<self.quiet_until
    def control(self,action):
        # The shared ReadSpeaker or eSpeak player is also spoken to directly by Companion. This
        # thread can reach a stop or pause a moment late, after Companion has queued a reply,
        # and must never silence that reply (Will, December 13, 2026: voice command replies and
        # the wake up and go to sleep prompts were lost). So note which phrase was current.
        settings=getattr(self,'settings',())
        player=settings[3] if len(settings)>3 else None
        self.queue.put((action,getattr(player,'generation',None)))
    @staticmethod
    def _still_current(player,request):
        """True when the shared player says nothing newer than when this request was made."""
        asked=request[1] if len(request)>1 else None
        return asked is None or getattr(player,'generation',None)==asked
    def interrupt(self,notify=True):
        if notify and hasattr(self,'narration_interrupt'):
            self.narration_interrupt.set()
            if getattr(self,'ai',None):self.ai.interrupt()
            settings=getattr(self,'settings',())
            if len(settings)>3 and settings[3]:settings[3].interrupt()
        while True:
            try:self.queue.get_nowait()
            except queue.Empty:break
        self.control('interrupt')
    def poll_control(self,pressed):
        # Control also silences Companion when the guided browser has focus.
        if pressed and not getattr(self,'ctrl_down',False):self.interrupt()
        self.ctrl_down=pressed

    def run(self):
        import pythoncom
        from win32com.client import Dispatch
        pythoncom.CoInitialize()
        try:
            from speech32 import with_32bit_voices
            voice=with_32bit_voices(Dispatch('SAPI.SpVoice'));chosen=None;applied=None  # 32-bit voices too (speech32.py)
            # Whether the Windows voice has words to stop. With ReadSpeaker or eSpeak speaking, each
            # key press skipped nothing but still waited for Windows to stop (Will, November 17,
            # 2026: quick keys lagged; one stop took 0.7 seconds).
            windows_spoke=False
            while True:
                if sys.platform=='win32':
                    import ctypes
                    self.poll_control(bool(ctypes.windll.user32.GetAsyncKeyState(0x11)&0x8000))
                try:text=self.queue.get(timeout=.02)
                except queue.Empty:
                    self.active=self.active and (not bool(voice.WaitUntilDone(0)) or bool(self.settings[3] and self.settings[3].enabled and self.settings[3].busy()))
                    if self.active and not getattr(self,'paused',False):self.quiet_until=time.monotonic()+.15
                    continue
                if text is None:return
                voice_id,rate,volume,espeak=self.settings[:4];pitch=self.settings[4] if len(self.settings)>4 else 0
                try:
                    preview=isinstance(text,tuple) and text[0]=='preview'
                    if preview:
                        _,text,settings=text
                        voice_id,rate,volume,espeak,pitch=settings
                    if isinstance(text,tuple):
                        action=text[0]
                        current=bool(espeak) and self._still_current(espeak,text)
                        if action=='pause':
                            if not getattr(self,'paused',False):voice.Pause()
                            self.paused=True
                            if current:espeak.pause()
                        elif action in ('resume','interrupt'):
                            if getattr(self,'paused',False):voice.Resume()
                            self.paused=False
                            if action=='interrupt':
                                stop_started=time.monotonic()
                                if windows_spoke:voice.Speak('',3);windows_spoke=False
                                self.active=False;self.quiet_until=time.monotonic()+.15
                                self.stop_seconds=getattr(self,'stop_seconds',0.0)+time.monotonic()-stop_started
                                if current:espeak.interrupt()
                            elif current:espeak.resume()
                        continue
                    if getattr(self,'paused',False):voice.Resume();self.paused=False
                    self.active=True
                    from capital_feedback import prepare,play_sound
                    text=prepare(text,getattr(self,'capital_letters','do nothing'));play_sound(text)
                    if espeak and (preview or espeak.enabled):espeak.interrupt();espeak.speak(text,rate,volume);continue
                    if voice_id and voice_id!=chosen:
                        voices=voice.GetVoices()
                        token=next((voices.Item(i) for i in range(voices.Count) if voices.Item(i).Id==voice_id),None)
                        if token:voice.Voice=token
                        chosen=voice_id;applied=None   # a new voice gets the rate and volume again
                    # Each setting is a call into the voice; set it only when it changed, so a key's
                    # word starts sooner (Will, November 12, 2026: keys felt slow).
                    if applied!=(rate,volume):voice.Rate=rate;voice.Volume=volume;applied=(rate,volume)
                    from voice_pitch import sapi_speak
                    windows_spoke=True;sapi_speak(voice,text,pitch)
                    # How long the words waited after Companion asked for them (response_times.py).
                    report=getattr(self,'on_timing',None);asked=getattr(self,'requested_at',None)
                    if report and asked and not preview:
                        report(time.monotonic()-asked,getattr(self,'stop_seconds',0.0))
                    self.requested_at=None;self.stop_seconds=0.0
                except Exception as exc:self.problem=type(exc).__name__
        except Exception as exc:
            self.problem=type(exc).__name__;self.active=False
        finally:
            from speech32 import HybridVoice
            if isinstance(locals().get('voice'),HybridVoice):locals()['voice'].close()  # the 32-bit helper ends with this thread
            pythoncom.CoUninitialize()
    def close(self):self.queue.put(None)
