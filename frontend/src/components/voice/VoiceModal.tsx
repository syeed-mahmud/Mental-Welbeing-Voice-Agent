import { useEffect, useRef, useState, useCallback } from 'react';
import * as THREE from 'three';
import { getSession } from '@/lib/auth';
import { getConfig } from '@/lib/config';

interface VoiceModalProps {
  isOpen: boolean;
  onClose: () => void;
}

type SessionState = 'idle' | 'listening' | 'speaking';

interface Message {
  role: 'user' | 'agent';
  text: string;
}

export default function VoiceModal({ isOpen, onClose }: VoiceModalProps) {
  const popupRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const transcriptBodyRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLInputElement>(null);

  const [sessionOn, setSessionOn] = useState(false);
  const [transcriptOpen, setTranscriptOpen] = useState(false);
  const [state, setState] = useState<SessionState>('idle');
  const [status, setStatus] = useState('System Standby');
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [composerText, setComposerText] = useState('');

  const lkRoomRef = useRef<any>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const threeRef = useRef<{ start: () => void; stop: () => void } | null>(null);

  // Timer
  useEffect(() => {
    if (sessionOn) {
      setSeconds(0);
      timerRef.current = setInterval(() => setSeconds(s => s + 1), 1000);
    } else {
      if (timerRef.current) clearInterval(timerRef.current);
      setSeconds(0);
    }
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [sessionOn]);

  const formatTime = (s: number) => {
    const m = String(Math.floor(s / 60)).padStart(2, '0');
    const sec = String(s % 60).padStart(2, '0');
    return `${m}:${sec}`;
  };

  // Three.js for voice canvas
  useEffect(() => {
    if (!isOpen || !canvasRef.current) return;
    const canvas = canvasRef.current;
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.z = 3;

    const COUNT = 1200;
    const positions = new Float32Array(COUNT * 3);
    const sizes = new Float32Array(COUNT);
    for (let i = 0; i < COUNT; i++) {
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      const r = 1 + Math.random() * 1.5;
      positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      positions[i * 3 + 2] = r * Math.cos(phi);
      sizes[i] = 1 + Math.random() * 2;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('size', new THREE.BufferAttribute(sizes, 1));

    const mat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uReactivity: { value: 0 } },
      vertexShader: `
        attribute float size; uniform float uTime; uniform float uReactivity; varying float vA;
        void main(){
          vec3 p=position;
          float r=uReactivity;
          p.x+=sin(uTime*0.3+position.y*3.0)*(0.08+r*0.25);
          p.y+=cos(uTime*0.25+position.x*3.0)*(0.06+r*0.2);
          vA=0.2+0.2*sin(uTime*0.6+position.z*4.0)+r*0.3;
          vec4 mv=modelViewMatrix*vec4(p,1.0);
          gl_PointSize=(size+r*3.0)*(200.0/-mv.z);
          gl_Position=projectionMatrix*mv;
        }`,
      fragmentShader: `
        varying float vA;
        void main(){
          float d=length(gl_PointCoord-0.5);
          if(d>0.5)discard;
          float a=smoothstep(0.5,0.1,d)*vA;
          gl_FragColor=vec4(0.4,0.91,0.98,a);
        }`,
    });

    const points = new THREE.Points(geo, mat);
    scene.add(points);

    let raf = 0;
    let running = true;
    const clock = new THREE.Clock();
    const animate = () => {
      if (!running) return;
      raf = requestAnimationFrame(animate);
      mat.uniforms.uTime.value = clock.getElapsedTime();
      points.rotation.y = clock.getElapsedTime() * 0.03;
      renderer.render(scene, camera);
    };

    threeRef.current = {
      start: () => { running = true; clock.start(); animate(); },
      stop: () => { running = false; cancelAnimationFrame(raf); },
    };
    threeRef.current.start();

    const onResize = () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    };
    window.addEventListener('resize', onResize);

    return () => {
      running = false;
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', onResize);
      renderer.dispose(); geo.dispose(); mat.dispose();
      threeRef.current = null;
    };
  }, [isOpen]);

  const addMessage = useCallback((role: 'user' | 'agent', text: string) => {
    setMessages(prev => [...prev, { role, text }]);
  }, []);

  const startCall = useCallback(async () => {
    setState('listening');
    setSessionOn(true);
    setTranscriptOpen(true);
    setStatus('Connecting…');

    const session = await getSession();
    if (!session) {
      setStatus('Please sign in');
      addMessage('agent', "I need to know who I'm speaking with. Redirecting to sign in…");
      setTimeout(() => { window.location.href = '/login'; }, 1500);
      return;
    }

    const cfg = getConfig();
    const apiBase = cfg?.apiBaseUrl || '';
    try {
      const r = await fetch(apiBase + '/api/livekit-token', {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + session.access_token },
      });
      if (!r.ok) throw new Error('token endpoint ' + r.status);
      const tokenResp = await r.json();

      const { Room, RoomEvent, Track } = await import('livekit-client');
      const room = new Room({ adaptiveStream: true, dynacast: true });

      room.on(RoomEvent.Disconnected, () => { endCall(); });
      room.on(RoomEvent.TrackSubscribed, (track: any) => {
        if (track.kind === Track.Kind.Audio) {
          const el = track.attach();
          el.style.display = 'none';
          document.body.appendChild(el);
        }
      });
      room.on(RoomEvent.TranscriptionReceived, (segments: any[], participant: any) => {
        const isUser = participant?.isLocal;
        for (const seg of segments) {
          if (!seg.final) continue;
          const text = (seg.text || '').trim();
          if (text) addMessage(isUser ? 'user' : 'agent', text);
        }
      });
      room.on(RoomEvent.ActiveSpeakersChanged, (speakers: any[]) => {
        const agentSpeaking = speakers.some((p: any) => !p.isLocal);
        if (agentSpeaking) { setState('speaking'); setStatus('Speaking'); }
        else { setState('listening'); setStatus('Listening · say anything'); }
      });

      await room.connect(tokenResp.wsUrl, tokenResp.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      lkRoomRef.current = room;
      setStatus('Listening · say anything');
    } catch (e) {
      console.error('LiveKit connect failed', e);
      setStatus('Connection failed');
      addMessage('agent', "I couldn't join the room. Please try again.");
    }
  }, [addMessage]);

  const endCall = useCallback(() => {
    setState('idle');
    setSessionOn(false);
    setTranscriptOpen(false);
    setStatus('System Standby');
    setMuted(false);
    setMessages([]);
    setComposerText('');
    if (lkRoomRef.current) {
      try { lkRoomRef.current.disconnect(); } catch {}
      lkRoomRef.current = null;
    }
  }, []);

  const handleClose = () => { endCall(); onClose(); };

  const sendText = () => {
    const text = composerText.trim();
    if (!text) return;
    setComposerText('');
    addMessage('user', text);
    setTranscriptOpen(true);
    if (lkRoomRef.current?.localParticipant) {
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ type: 'user_text', text }));
        lkRoomRef.current.localParticipant.publishData(payload, { reliable: true, topic: 'lk.chat' });
      } catch {}
    }
  };

  const toggleMute = async () => {
    if (lkRoomRef.current) {
      await lkRoomRef.current.localParticipant.setMicrophoneEnabled(muted);
    }
    setMuted(!muted);
  };

  // Auto-scroll transcript
  useEffect(() => {
    if (transcriptBodyRef.current) {
      transcriptBodyRef.current.scrollTop = transcriptBodyRef.current.scrollHeight;
    }
  }, [messages]);

  if (!isOpen) return null;

  return (
    <div ref={popupRef} className={`voice-popup-root is-open`} role="dialog" aria-modal="true"
      data-session={sessionOn ? 'on' : 'off'}
      data-transcript={transcriptOpen ? 'open' : 'closed'}
      data-state={state}>
      <canvas ref={canvasRef} id="voiceWebglCanvas" />
      <div className="voice-bg-overlay" />
      <div className="voice-grid-frame">
        <span className="c-tl" /><span className="c-tr" />
        <span className="c-bl" /><span className="c-br" />
      </div>

      <div className="voice-hud">
        {/* Top */}
        <div className="voice-hud-top">
          <div className="voice-hud-brand">
            <iconify-icon icon="solar:soundwave-circle-linear" style={{ fontSize: '22px', color: 'rgba(255,255,255,0.85)' }} />
            <span>Kensho</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <button className="voice-transcript-toggle" aria-pressed={transcriptOpen ? 'true' : 'false'} onClick={() => setTranscriptOpen(!transcriptOpen)}>
              <iconify-icon icon="solar:chat-line-linear" style={{ fontSize: '14px' }} /><span>Transcript</span>
            </button>
            <p className="voice-timer">{formatTime(seconds)}</p>
            <button className="voice-close" onClick={handleClose} aria-label="Close">
              <iconify-icon icon="solar:close-square-linear" style={{ fontSize: '18px' }} />
            </button>
          </div>
        </div>

        {/* Center */}
        <div className="voice-hud-center">
          <p className="voice-agent-status">{status}</p>
          <h2 className="voice-agent-title">Speak when you're ready.</h2>
          <p className="voice-agent-subtitle">A calm voice for mental health wellbeing. Sessions are private — calls are never recorded.</p>
          <p className="voice-agent-subtitle voice-agent-hint"><iconify-icon icon="solar:lightbulb-linear" aria-hidden="true" /><span><strong>Tips.</strong> To speak another language, just ask the agent to switch at the start — or say it in your own language and it will follow.</span></p>
          <button className="voice-start-session" onClick={startCall}>
            <span className="voice-start-session-icon">
              <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />
            </span>
            <span>Start session</span>
          </button>
        </div>

        {/* Bottom */}
        <div className="voice-hud-bottom">
          <div className="voice-composer">
            <input ref={composerRef} type="text" className="voice-composer-input" placeholder="Type a message, or tap the phone to talk…"
              value={composerText} onChange={e => setComposerText(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') sendText(); }} />
            <div className="voice-composer-actions">
              <button className={`voice-composer-btn is-send`} disabled={!composerText.trim()} onClick={sendText}>
                <iconify-icon icon="solar:arrow-up-linear" style={{ fontSize: '18px' }} />
              </button>
              <span className="voice-composer-divider" />
              <button className={`voice-composer-btn ${muted ? 'is-muted' : ''}`} onClick={toggleMute}>
                <iconify-icon icon={muted ? 'solar:microphone-off-linear' : 'solar:microphone-3-linear'} style={{ fontSize: '20px' }} />
              </button>
              <button className="voice-composer-btn is-end" onClick={endCall}>
                <iconify-icon icon="solar:phone-end-linear" style={{ fontSize: '22px' }} />
              </button>
            </div>
          </div>
          <p className="voice-footnote">Sessions are private · need urgent help? <a href="tel:+8801779554391" style={{ color: '#E07A5F' }}>Kaan Pete Roi</a></p>
        </div>
      </div>

      {/* Transcript */}
      <aside className="voice-transcript">
        <div className="voice-transcript-head">
          <h4>Transcript</h4>
          <span className="voice-transcript-status">Live</span>
        </div>
        <div className="voice-transcript-body" ref={transcriptBodyRef}>
          {messages.length === 0 ? (
            <div className="voice-transcript-empty">
              Conversation will appear here once the session starts.<br />You can type or speak — Kensho responds either way.
            </div>
          ) : (
            messages.map((m, i) => (
              <div key={i} className={`voice-msg ${m.role === 'user' ? 'is-user' : 'is-agent'}`}>
                <div className="voice-msg-meta">{m.role === 'user' ? 'You' : 'Kensho'}</div>
                <div className="voice-msg-bubble">{m.text}</div>
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}
