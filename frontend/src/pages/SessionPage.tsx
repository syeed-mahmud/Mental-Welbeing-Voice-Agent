import { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import KenshoLogo from '@/components/KenshoLogo';
import * as THREE from 'three';
import { Room, RoomEvent, Track, type RemoteParticipant, type RemoteTrack } from 'livekit-client';
import { getSession } from '@/lib/auth';
import { getLanguage } from '@/lib/language';
import { getConfig } from '@/lib/config';
import '@/styles/auth.css';
import { usePageMeta } from '@/lib/pageMeta';

interface Message {
    id: number;
    role: 'user' | 'agent' | 'system';   // 'system' = a call event like a transfer notice
    text: string;
    speaker: string;   // display label captured when spoken ("You" or the active agent)
}

type SessionState = 'off' | 'connecting' | 'on';
type AgentState = 'idle' | 'listening' | 'speaking';

/** Share the caller's live GPS with the agent via participant attributes so
 *  it can answer "near me" questions.
 *
 *  Two-stage so we ALWAYS get *something* fast: (1) an immediate low-accuracy
 *  getCurrentPosition that accepts a cached/coarse fix — this fires reliably
 *  even on a laptop with no GPS chip; (2) a high-accuracy watchPosition that
 *  refines it and follows the caller if they move. A pure high-accuracy watch
 *  can time out and never fire on desktop, leaving the agent with no location
 *  at all — hence stage 1. Publishes `user_accuracy` so the agent can hedge
 *  rough fixes. Returns the watch id to clear on hang-up, or null. Silently
 *  no-ops on denial / no geolocation (agent falls back to asking the area). */
function shareDeviceLocation(room: Room): number | null {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
        console.warn('[kensho] geolocation API unavailable in this browser');
        return null;
    }
    console.info('[kensho] requesting device location…');

    let bestAccuracy = Infinity;
    const onPosition = (pos: GeolocationPosition) => {
        const { latitude, longitude, accuracy } = pos.coords;
        // Ignore a fix markedly worse than the best seen, so a stray coarse
        // reading can't overwrite a good one; allow equal/better + movement.
        if (bestAccuracy !== Infinity && accuracy > bestAccuracy * 1.5) return;
        bestAccuracy = Math.min(bestAccuracy, accuracy);
        room.localParticipant
            .setAttributes({
                user_lat: String(latitude),
                user_lng: String(longitude),
                user_accuracy: String(Math.round(accuracy)),
            })
            .then(() => console.info('[kensho] location shared:', latitude, longitude, `±${Math.round(accuracy)}m`))
            .catch((e) => console.warn('[kensho] setAttributes(location) failed:', e));
    };
    const onError = (err: GeolocationPositionError) =>
        console.info('[kensho] location unavailable:', err.code, err.message);

    // Stage 1 — fast, accepts a coarse/cached fix so we have something quickly.
    navigator.geolocation.getCurrentPosition(onPosition, onError, {
        enableHighAccuracy: false, timeout: 10_000, maximumAge: 300_000,
    });
    // Stage 2 — refine + follow movement with a precise fix when available.
    return navigator.geolocation.watchPosition(onPosition, onError, {
        enableHighAccuracy: true, timeout: 20_000, maximumAge: 0,
    });
}

export default function SessionPage() {
  usePageMeta({ title: 'Session' });
    const navigate = useNavigate();

    // ── DOM refs ────────────────────────────────────────────────
    const canvasRef        = useRef<HTMLCanvasElement>(null);
    const transcriptRef    = useRef<HTMLDivElement>(null);
    const composerInputRef = useRef<HTMLInputElement>(null);
    const popupRef         = useRef<HTMLDivElement>(null);

    // ── State ───────────────────────────────────────────────────
    const [sessionState,    setSessionState]    = useState<SessionState>('off');
    const [agentState,      setAgentState]      = useState<AgentState>('idle');
    const [transcriptState, setTranscriptState] = useState<'closed' | 'open'>('closed');
    const [isMuted,         setIsMuted]         = useState(false);
    const [seconds,         setSeconds]         = useState(0);
    const [inputText,       setInputText]       = useState('');
    const [isComposerOpen,  setIsComposerOpen]  = useState(false);
    const [messages,        setMessages]        = useState<Message[]>([]);
    const [statusOverride,  setStatusOverride]  = useState<string | null>(null);

    // ── Mutable refs (avoid stale closures in Three loop) ───────
    const sessionStateRef    = useRef(sessionState);
    const isMutedRef         = useRef(isMuted);
    const speakingBurstRef   = useRef(0);
    const timerIntervalRef   = useRef<ReturnType<typeof setInterval> | null>(null);
    const currentReactivity  = useRef(0);

    // Audio analyser refs (fed from LK local track)
    const audioCtxRef  = useRef<AudioContext | null>(null);
    const analyserRef  = useRef<AnalyserNode | null>(null);
    const dataArrayRef = useRef<Uint8Array | null>(null);
    const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null);

    // LiveKit refs
    const roomRef          = useRef<Room | null>(null);
    const audioElementsRef = useRef<HTMLAudioElement[]>([]);
    const geoWatchRef      = useRef<number | null>(null);
    // Display name of the agent currently speaking — the backend publishes it
    // as the `agent_name` participant attribute on each handoff.
    const agentNameRef     = useRef<string>('Kensho');

    // Three refs
    const uniformsRef = useRef<{ time: { value: number }; audioReactivity: { value: number } } | null>(null);
    const mouseRef    = useRef({ x: 0, y: 0 });

    // ── Sync refs with state ─────────────────────────────────────
    useEffect(() => { sessionStateRef.current  = sessionState; }, [sessionState]);
    useEffect(() => { isMutedRef.current       = isMuted;      }, [isMuted]);

    // ── Auto-scroll transcript ───────────────────────────────────
    useEffect(() => {
        if (transcriptRef.current) {
            transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight;
        }
    }, [messages]);

    // ── Timer (runs only when fully connected) ───────────────────
    useEffect(() => {
        if (sessionState === 'on') {
            timerIntervalRef.current = setInterval(() => setSeconds(s => s + 1), 1000);
        } else {
            if (timerIntervalRef.current) clearInterval(timerIntervalRef.current);
            if (sessionState === 'off') setSeconds(0);
        }
        return () => { if (timerIntervalRef.current) clearInterval(timerIntervalRef.current); };
    }, [sessionState]);

    const formatTime = (s: number) =>
        `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;

    const addMessage = useCallback((role: 'user' | 'agent', text: string) => {
        if (!text) return;
        const speaker = role === 'user' ? 'You' : agentNameRef.current;
        setMessages(prev => [...prev, { id: Date.now() + Math.random(), role, text, speaker }]);
    }, []);

    const addSystemMessage = useCallback((text: string) => {
        setMessages(prev => [...prev, { id: Date.now() + Math.random(), role: 'system', text, speaker: '' }]);
    }, []);

    // ── Wire AnalyserNode to a MediaStreamTrack ──────────────────
    const attachAnalyser = useCallback((track: MediaStreamTrack) => {
        try {
            const ctx = audioCtxRef.current ?? new (window.AudioContext || (window as any).webkitAudioContext)();
            audioCtxRef.current = ctx;
            const stream = new MediaStream([track]);
            const source = ctx.createMediaStreamSource(stream);
            const analyser = ctx.createAnalyser();
            analyser.fftSize = 256;
            source.connect(analyser);
            // NOTE: do not connect analyser to ctx.destination — we don't want playback
            sourceNodeRef.current = source;
            analyserRef.current = analyser;
            dataArrayRef.current = new Uint8Array(analyser.frequencyBinCount);
        } catch (err) {
            console.warn('[kensho] analyser wiring failed:', err);
        }
    }, []);

    const teardownAnalyser = useCallback(() => {
        try { sourceNodeRef.current?.disconnect(); } catch { /* noop */ }
        sourceNodeRef.current = null;
        analyserRef.current   = null;
        dataArrayRef.current  = null;
        if (audioCtxRef.current) {
            try { audioCtxRef.current.close(); } catch { /* noop */ }
            audioCtxRef.current = null;
        }
    }, []);

    // ── Connect to LiveKit ───────────────────────────────────────
    const startCall = useCallback(async () => {
        if (sessionStateRef.current !== 'off') return;

        setSessionState('connecting');
        setAgentState('idle');
        setStatusOverride('Connecting…');
        setTranscriptState('closed');
        setIsComposerOpen(false);
        setMessages([]);
        setSeconds(0);
        agentNameRef.current = 'Kensho';

        const session = await getSession();
        if (!session) {
            setStatusOverride('Please sign in');
            navigate('/login?from=/session');
            return;
        }

        const cfg = getConfig();
        const apiBase = cfg?.apiBaseUrl || '';

        try {
            const tokenResp = await fetch(apiBase + '/api/livekit-token', {
                method: 'POST',
                headers: { Authorization: 'Bearer ' + session.access_token },
            });
            if (!tokenResp.ok) {
                throw new Error('token endpoint returned ' + tokenResp.status);
            }
            const { wsUrl, token } = await tokenResp.json();

            const room = new Room({ adaptiveStream: true, dynacast: true });
            roomRef.current = room;

            room.on(RoomEvent.Disconnected, () => {
                if (sessionStateRef.current !== 'off') endCall();
            });

            room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
                if (track.kind === Track.Kind.Audio) {
                    const el = track.attach() as HTMLAudioElement;
                    el.style.display = 'none';
                    document.body.appendChild(el);
                    audioElementsRef.current.push(el);
                }
            });

            room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
                track.detach().forEach((el) => el.remove());
            });

            // Track which agent is currently speaking. The backend publishes
            // the active agent's display name as the `agent_name` attribute on
            // every handoff; label transcript lines with it.
            const readAgentName = (p?: RemoteParticipant) => {
                const n = p?.attributes?.agent_name;
                if (!n || n === agentNameRef.current) return;
                // A change away from a real agent (not the initial default) is a
                // live handoff — surface it like a phone transfer.
                if (agentNameRef.current !== 'Kensho') addSystemMessage('Transferring call…');
                agentNameRef.current = n;
            };
            room.on(RoomEvent.ParticipantAttributesChanged, (_changed, participant) => {
                if (!(participant as RemoteParticipant)?.isLocal) readAgentName(participant as RemoteParticipant);
            });
            room.on(RoomEvent.ParticipantConnected, (p) => readAgentName(p));

            room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
                const isUser = (participant as RemoteParticipant | undefined)?.isLocal === false
                    ? false
                    : (participant as any)?.isLocal ?? false;
                for (const seg of segments) {
                    if (!seg.final) continue;
                    const text = (seg.text || '').trim();
                    if (text) addMessage(isUser ? 'user' : 'agent', text);
                }
            });

            room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
                const agentSpeaking = speakers.some((p: any) => !p.isLocal);
                if (agentSpeaking) {
                    setAgentState('speaking');
                    speakingBurstRef.current = 1;
                } else {
                    setAgentState('listening');
                    speakingBurstRef.current = 0;
                }
            });

            await room.connect(wsUrl, token);
            // The agent may already be in the room — read its current name.
            room.remoteParticipants.forEach((p) => readAgentName(p));
            // Tell the agent which language to open its STT in, BEFORE any
            // audio flows. Deepgram's multilingual mode covers 10 languages and
            // Bangla is not one of them, so without this a Bangla caller's
            // first turns come back as Devanagari nonsense until the agent's
            // background detector settles. Deliberately independent of the
            // geolocation block below — a caller who denies location must still
            // get their language through.
            try {
                // user_tz lets the agent say "earlier today" rather than guess
                // how long ago the last call was (profiles.timezone is unset).
                const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
                await room.localParticipant.setAttributes({ user_lang: getLanguage(), user_tz: tz });
                console.info('[kensho] language shared:', getLanguage());
            } catch (e) {
                console.warn('[kensho] setAttributes(user_lang) failed:', e);
            }

            await room.localParticipant.setMicrophoneEnabled(true);

            // Share live device location (non-blocking) for "near me" queries.
            geoWatchRef.current = shareDeviceLocation(room);

            // Hook the analyser to the published mic track for visual reactivity.
            const mic = room.localParticipant.getTrackPublication(Track.Source.Microphone);
            const micTrack = mic?.track?.mediaStreamTrack;
            if (micTrack) attachAnalyser(micTrack);

            setSessionState('on');
            setAgentState('listening');
            setStatusOverride(null);
        } catch (err) {
            console.error('[kensho] LiveKit connect failed:', err);
            setStatusOverride('Connection failed');
            addMessage('agent', "I couldn't join the room. Please try again.");
            setSessionState('off');
        }
    }, [addMessage, addSystemMessage, attachAnalyser, navigate]);

    // ── End call ────────────────────────────────────────────────
    const endCall = useCallback(() => {
        setSessionState('off');
        setAgentState('idle');
        setTranscriptState('closed');
        setIsMuted(false);
        setInputText('');
        setIsComposerOpen(false);
        setStatusOverride(null);
        speakingBurstRef.current = 0;

        // Stop watching location
        if (geoWatchRef.current !== null && navigator.geolocation) {
            try { navigator.geolocation.clearWatch(geoWatchRef.current); } catch { /* noop */ }
            geoWatchRef.current = null;
        }

        // Disconnect LK
        try { roomRef.current?.disconnect(); } catch { /* noop */ }
        roomRef.current = null;

        // Detach audio elements
        for (const el of audioElementsRef.current) {
            try { el.remove(); } catch { /* noop */ }
        }
        audioElementsRef.current = [];

        teardownAnalyser();

        // Don't drop messages immediately — let user see them. They reset on next start.
        navigate('/session');
    }, [navigate, teardownAnalyser]);

    // ── Mute toggle (controls LK local track) ────────────────────
    const toggleMute = useCallback(async () => {
        const room = roomRef.current;
        if (!room) {
            setIsMuted(m => !m);
            return;
        }
        const next = !isMutedRef.current;
        try {
            await room.localParticipant.setMicrophoneEnabled(!next);
            setIsMuted(next);
        } catch (err) {
            console.warn('[kensho] toggleMute failed:', err);
        }
    }, []);

    // ── Send typed message via LK data channel ────────────────────
    const sendUserText = useCallback(() => {
        const text = inputText.trim();
        if (!text) return;
        addMessage('user', text);
        setInputText('');

        const room = roomRef.current;
        if (room?.localParticipant) {
            try {
                const payload = new TextEncoder().encode(JSON.stringify({ type: 'user_text', text }));
                room.localParticipant.publishData(payload, { reliable: true, topic: 'lk.chat' });
            } catch (err) {
                console.warn('[kensho] publishData failed:', err);
            }
        }
    }, [inputText, addMessage]);

    // ── Keyboard shortcuts ───────────────────────────────────────
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape' && sessionStateRef.current !== 'off') endCall();
            if (
                e.key.toLowerCase() === 'm'
                && sessionStateRef.current === 'on'
                && document.activeElement !== composerInputRef.current
            ) {
                void toggleMute();
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [endCall, toggleMute]);

    useEffect(() => {
        if (isComposerOpen && composerInputRef.current) {
            composerInputRef.current.focus();
        }
    }, [isComposerOpen]);

    // ── Mouse tracking for Three ─────────────────────────────────
    useEffect(() => {
        const onMove = (e: MouseEvent) => {
            mouseRef.current.x = (e.clientX / window.innerWidth)  - 0.5;
            mouseRef.current.y = (e.clientY / window.innerHeight) - 0.5;
        };
        window.addEventListener('mousemove', onMove);
        return () => window.removeEventListener('mousemove', onMove);
    }, []);

    // ── Cleanup on unmount ───────────────────────────────────────
    useEffect(() => {
        return () => {
            try { roomRef.current?.disconnect(); } catch { /* noop */ }
            for (const el of audioElementsRef.current) {
                try { el.remove(); } catch { /* noop */ }
            }
            teardownAnalyser();
        };
    }, [teardownAnalyser]);

    // ── Three.js scene ───────────────────────────────────────────
    useEffect(() => {
        const canvas = canvasRef.current;
        if (!canvas) return;

        const scene    = new THREE.Scene();
        const camera   = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 1000);
        camera.position.set(0, 4, 12);
        camera.lookAt(0, 0, 0);

        const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
        renderer.setSize(window.innerWidth, window.innerHeight);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

        const count     = 22000;
        const positions = new Float32Array(count * 3);
        const colors    = new Float32Array(count * 3);
        const color     = new THREE.Color();

        for (let i = 0; i < count; i++) {
            const r      = 2.5 + Math.pow(Math.random(), 2) * 12;
            const theta  = Math.random() * Math.PI * 2;
            const ySpread = Math.max(0, (1 - (r - 2.5) / 12)) * 1.5;
            const y      = (Math.random() - 0.5) * ySpread;

            positions[i * 3]     = Math.cos(theta) * r;
            positions[i * 3 + 1] = y;
            positions[i * 3 + 2] = Math.sin(theta) * r;

            const t = Math.max(0, 1.0 - (r - 2.5) / 10);
            color.setHSL(0.6 - t * 0.15, 0.9, 0.1 + t * 0.7);
            colors[i * 3]     = color.r;
            colors[i * 3 + 1] = color.g;
            colors[i * 3 + 2] = color.b;
        }

        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position',    new THREE.BufferAttribute(positions, 3));
        geo.setAttribute('customColor', new THREE.BufferAttribute(colors, 3));

        const uniforms = {
            time:            { value: 0.0 },
            audioReactivity: { value: 0.0 },
        };
        uniformsRef.current = uniforms;

        const vertexShader = /* glsl */`
            uniform float time;
            uniform float audioReactivity;
            attribute vec3 customColor;
            varying vec3 vColor;
            void main() {
                vColor = customColor;
                vec3 pos = position;
                float dist = length(pos.xz);
                float influence = max(0.0, 1.0 - (dist / 12.0));
                float nX = sin(pos.y * 5.0 + time * 1.5) * cos(pos.z * 5.0 + time * 1.0);
                float nY = cos(pos.x * 5.0 + time * 1.5) * sin(pos.z * 5.0 + time * 1.0);
                float nZ = sin(pos.x * 5.0 + time * 1.0) * cos(pos.y * 5.0 + time * 1.5);
                pos.x += nX * audioReactivity * influence * 1.6;
                pos.y += nY * audioReactivity * influence * 2.2;
                pos.z += nZ * audioReactivity * influence * 1.6;
                vec4 mv = modelViewMatrix * vec4(pos, 1.0);
                gl_PointSize = (3.5 + audioReactivity * 5.0) * (10.0 / -mv.z);
                gl_Position = projectionMatrix * mv;
            }
        `;

        const fragmentShader = /* glsl */`
            varying vec3 vColor;
            void main() {
                float d = length(gl_PointCoord - vec2(0.5));
                if (d > 0.5) discard;
                float a = smoothstep(0.5, 0.2, d);
                gl_FragColor = vec4(vColor, a * 0.9);
            }
        `;

        const material = new THREE.ShaderMaterial({
            uniforms,
            vertexShader,
            fragmentShader,
            transparent:  true,
            blending:     THREE.AdditiveBlending,
            depthWrite:   false,
        });

        const mesh = new THREE.Points(geo, material);
        mesh.rotation.x = Math.PI * 0.15;
        scene.add(mesh);

        const onResize = () => {
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        };
        window.addEventListener('resize', onResize);

        const clock = new THREE.Clock();
        let raf = 0;

        const animate = () => {
            raf = requestAnimationFrame(animate);
            uniforms.time.value = clock.getElapsedTime();

            // Audio reactivity from the LK mic analyser, when not muted.
            let targetReactivity = 0;
            if (analyserRef.current && dataArrayRef.current && !isMutedRef.current) {
                analyserRef.current.getByteFrequencyData(dataArrayRef.current as any);
                let sum = 0;
                const arr = dataArrayRef.current;
                for (let i = 0; i < arr.length; i++) sum += arr[i];
                targetReactivity = (sum / arr.length) / 100;
            }
            // Pulse while the agent is speaking (no remote analyser, so synthesise).
            if (speakingBurstRef.current > 0) {
                const t     = clock.getElapsedTime();
                const pulse = 0.18 + Math.abs(Math.sin(t * 1.8)) * 0.18;
                targetReactivity = Math.max(targetReactivity, pulse);
            }
            currentReactivity.current += (targetReactivity - currentReactivity.current) * 0.07;
            uniforms.audioReactivity.value = currentReactivity.current;

            mesh.rotation.y -= 0.0015;
            camera.position.x += (mouseRef.current.x * 3  - camera.position.x) * 0.05;
            camera.position.y += (-mouseRef.current.y * 3 + 4 - camera.position.y) * 0.05;
            camera.lookAt(0, 0, 0);

            renderer.render(scene, camera);
        };
        animate();

        return () => {
            cancelAnimationFrame(raf);
            window.removeEventListener('resize', onResize);
            renderer.dispose();
            geo.dispose();
            material.dispose();
        };
    }, []);

    // ── Status text ──────────────────────────────────────────────
    const statusText = statusOverride
        ?? (sessionState === 'connecting'
            ? 'Connecting…'
            : agentState === 'listening'
                ? (isMuted ? 'Muted · listening paused' : 'Listening · say anything')
                : agentState === 'speaking'
                    ? 'Speaking'
                    : 'System Standby');

    // ── Render ────────────────────────────────────────────────────
    return (
        <div
            ref={popupRef}
            id="voicePopup"
            className="voice-popup-root is-open"
            role="main"
            aria-labelledby="voiceAgentTitle"
            data-session={sessionState === 'on' ? 'on' : 'off'}
            data-transcript={transcriptState}
            data-state={agentState}
        >
            <canvas ref={canvasRef} id="voiceWebglCanvas" />
            {sessionState === 'off' && (
                <button
                    type="button"
                    className="voice-close voice-exit-btn"
                    aria-label="Back to home"
                    title="Back to home"
                    onClick={() => navigate('/')}
                >
                    <iconify-icon icon="solar:close-square-linear" style={{ fontSize: '18px' }} />
                </button>
            )}
            <div className="voice-bg-overlay" />
            <div className="voice-grid-frame">
                <span className="c-tl" /><span className="c-tr" />
                <span className="c-bl" /><span className="c-br" />
            </div>

            <div className="voice-hud">
                <div className="voice-hud-top">
                    <div className="voice-hud-brand">
                        <KenshoLogo size="md" href="/" />
                    </div>
                    <p className="voice-timer">{formatTime(seconds)}</p>
                </div>

                <div className="voice-hud-center">
                    <p className="voice-agent-status" aria-live="polite">{statusText}</p>
                    <h2 className="voice-agent-title" id="voiceAgentTitle">Speak when you're ready.</h2>
                    <p className="voice-agent-subtitle">
                        A calm voice for mental health wellbeing. Sessions are private — calls are never recorded.
                    </p>
                    <p className="voice-agent-subtitle voice-agent-hint">
                        <iconify-icon icon="solar:lightbulb-linear" aria-hidden="true" />
                        <span><strong>Tips.</strong> To speak another language, just ask the agent to switch at the start — or say it in your own language and it will follow.</span>
                    </p>
                    {sessionState === 'off' && (
                        <button
                            type="button"
                            className="voice-start-session"
                            aria-label="Start session"
                            onClick={() => void startCall()}
                        >
                            <span className="voice-start-session-icon">
                                <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />
                            </span>
                            <span>Start session</span>
                        </button>
                    )}
                </div>

                <div className="voice-hud-bottom">
                    <div className="voice-controls-row">
                        <div
                            className={`voice-composer ${isComposerOpen ? 'is-open' : ''}`}
                            role="group"
                            aria-label="Send a message"
                            aria-hidden={isComposerOpen ? 'false' : 'true'}
                        >
                            <input
                                ref={composerInputRef}
                                type="text"
                                className="voice-composer-input"
                                placeholder="Type a message…"
                                autoComplete="off"
                                aria-label="Message"
                                value={inputText}
                                onChange={e => setInputText(e.target.value)}
                                onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendUserText(); } }}
                            />
                            <div className="voice-composer-actions">
                                <button
                                    type="button"
                                    className="voice-composer-btn is-send"
                                    aria-label="Send"
                                    title="Send"
                                    disabled={!inputText.trim()}
                                    onClick={sendUserText}
                                >
                                    <iconify-icon icon="solar:arrow-up-linear" style={{ fontSize: '18px' }} />
                                </button>
                            </div>
                        </div>
                        <div className="voice-controls" role="group" aria-label="Session controls">
                            <button
                                type="button"
                                className="voice-control-btn"
                                aria-pressed={isComposerOpen ? 'true' : 'false'}
                                aria-label="Toggle keyboard input"
                                title="Keyboard"
                                onClick={() => setIsComposerOpen((v) => !v)}
                            >
                                <iconify-icon icon="solar:keyboard-linear" style={{ fontSize: '20px' }} />
                            </button>
                            <button
                                type="button"
                                className={`voice-control-btn${isMuted ? ' is-muted' : ''}`}
                                aria-label="Toggle mute"
                                title="Mute (M)"
                                disabled={sessionState !== 'on'}
                                onClick={() => void toggleMute()}
                            >
                                <iconify-icon
                                    icon={isMuted ? 'solar:microphone-slash-linear' : 'solar:microphone-3-linear'}
                                    style={{ fontSize: '20px' }}
                                />
                            </button>
                            <button
                                type="button"
                                className="voice-control-btn"
                                aria-pressed={transcriptState === 'open' ? 'true' : 'false'}
                                aria-label="Toggle transcript"
                                title="Transcript"
                                onClick={() => setTranscriptState(p => p === 'open' ? 'closed' : 'open')}
                            >
                                <iconify-icon icon="solar:chat-line-linear" style={{ fontSize: '19px' }} />
                            </button>
                            <button
                                type="button"
                                className="voice-control-btn is-end"
                                aria-label="End session"
                                title="End session"
                                onClick={endCall}
                            >
                            <iconify-icon icon="mdi:phone-hangup" style={{ fontSize: '22px' }} />
                            </button>
                        </div>
                    </div>
                    <p className="voice-footnote">Sessions are private · Encrypted in transit</p>
                </div>
            </div>

            <aside className="voice-transcript" aria-label="Conversation transcript">
                <div className="voice-transcript-head">
                    <h4>Transcript</h4>
                    <span className="voice-transcript-status">Live</span>
                </div>
                <div className="voice-transcript-body" ref={transcriptRef}>
                    {messages.length === 0 ? (
                        <div className="voice-transcript-empty">
                            Conversation will appear here once the session starts.<br />
                            You can type or speak — Kensho responds either way.
                        </div>
                    ) : messages.map((msg) => (
                        msg.role === 'system' ? (
                            <div key={msg.id} className="voice-msg-transfer">
                                <span className="voice-msg-transfer-dot" />
                                {msg.text}
                            </div>
                        ) : (
                            <div key={msg.id} className={`voice-msg ${msg.role === 'user' ? 'is-user' : 'is-agent'}`}>
                                <div className="voice-msg-meta">{msg.speaker || (msg.role === 'user' ? 'You' : 'Kensho')}</div>
                                <div className="voice-msg-bubble">
                                    {msg.text}
                                </div>
                            </div>
                        )
                    ))}
                </div>
            </aside>
        </div>
    );
}
