import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import * as THREE from 'three';
import '@/styles/auth.css';

const AGENT_REPLIES = [
    "I'm here. Take your time — there's no rush.",
    "That sounds heavy. Can you tell me a little more about when this started?",
    "Thank you for sharing that. What feels most present for you right now?",
    "I hear you. Sometimes naming the feeling out loud is enough — we can sit with it for a moment.",
    "Whatever you're carrying, you don't have to carry it alone tonight.",
    "Let's take a slow breath together. In… and out. I'm still here.",
    "If words don't come easily, that's okay too. We can just be quiet for a beat.",
];

interface Message {
    id: number;
    role: 'user' | 'agent';
    text: string;
    typing?: boolean;
}

export default function SessionPage() {
    const navigate = useNavigate();

    // ── DOM refs ────────────────────────────────────────────────
    const canvasRef        = useRef<HTMLCanvasElement>(null);
    const transcriptRef    = useRef<HTMLDivElement>(null);
    const composerInputRef = useRef<HTMLInputElement>(null);
    const popupRef         = useRef<HTMLDivElement>(null);

    // ── State ───────────────────────────────────────────────────
    const [sessionState,    setSessionState]    = useState<'off' | 'on'>('off');
    const [agentState,      setAgentState]      = useState<'idle' | 'listening' | 'speaking'>('idle');
    const [transcriptState, setTranscriptState] = useState<'closed' | 'open'>('closed');
    const [isMuted,         setIsMuted]         = useState(false);
    const [seconds,         setSeconds]         = useState(0);
    const [inputText,       setInputText]       = useState('');
    const [isComposerOpen,  setIsComposerOpen]  = useState(false);
    const [messages,        setMessages]        = useState<Message[]>([]);

    // ── Mutable refs (avoid stale closures in Three loop) ───────
    const sessionStateRef    = useRef(sessionState);
    const agentStateRef      = useRef(agentState);
    const isMutedRef         = useRef(isMuted);
    const isListeningRef     = useRef(false);          // mic active
    const agentTypingRef     = useRef(false);
    const agentReplyIdxRef   = useRef(0);
    const speakingBurstRef   = useRef(0);
    const speakTimeoutRef    = useRef<ReturnType<typeof setTimeout> | null>(null);
    const timerIntervalRef   = useRef<ReturnType<typeof setInterval> | null>(null);
    const currentReactivity  = useRef(0);

    // Audio refs
    const audioCtxRef  = useRef<AudioContext | null>(null);
    const analyserRef  = useRef<AnalyserNode | null>(null);
    const dataArrayRef = useRef<Uint8Array | null>(null);
    const micStreamRef = useRef<MediaStream | null>(null);

    // Three refs
    const uniformsRef = useRef<{ time: { value: number }; audioReactivity: { value: number } } | null>(null);
    const mouseRef    = useRef({ x: 0, y: 0 });

    // ── Sync refs with state ─────────────────────────────────────
    useEffect(() => { sessionStateRef.current  = sessionState; }, [sessionState]);
    useEffect(() => { agentStateRef.current    = agentState;   }, [agentState]);
    useEffect(() => { isMutedRef.current       = isMuted;      }, [isMuted]);

    // ── Auto-scroll transcript ───────────────────────────────────
    useEffect(() => {
        if (transcriptRef.current) {
            transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight;
        }
    }, [messages]);

    // ── Timer ────────────────────────────────────────────────────
    useEffect(() => {
        if (sessionState === 'on') {
            timerIntervalRef.current = setInterval(() => setSeconds(s => s + 1), 1000);
        } else {
            if (timerIntervalRef.current) clearInterval(timerIntervalRef.current);
            setSeconds(0);
        }
        return () => { if (timerIntervalRef.current) clearInterval(timerIntervalRef.current); };
    }, [sessionState]);

    const formatTime = (s: number) =>
        `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;

    // ── Agent reply streaming ────────────────────────────────────
    const streamAgentMessage = useCallback((text: string, onDone?: () => void) => {
        if (agentTypingRef.current) return;
        agentTypingRef.current = true;
        speakingBurstRef.current = 1;

        setAgentState('speaking');

        const msgId = Date.now();
        setMessages(prev => [...prev, { id: msgId, role: 'agent', text: '', typing: true }]);

        let i = 0;
        const tick = () => {
            if (i <= text.length) {
                const slice = text.slice(0, i);
                setMessages(prev =>
                    prev.map(m => m.id === msgId ? { ...m, text: slice } : m)
                );
                i++;
                setTimeout(tick, 22 + Math.random() * 24);
            } else {
                setMessages(prev =>
                    prev.map(m => m.id === msgId ? { ...m, typing: false } : m)
                );
                agentTypingRef.current  = false;
                speakingBurstRef.current = 0;

                setTimeout(() => {
                    if (sessionStateRef.current !== 'on') return;
                    if (isListeningRef.current) {
                        setAgentState('listening');
                    } else {
                        setAgentState('idle');
                    }
                    onDone?.();
                }, 350);
            }
        };
        tick();
    }, []);

    const nextAgentReply = () => {
        const r = AGENT_REPLIES[agentReplyIdxRef.current % AGENT_REPLIES.length];
        agentReplyIdxRef.current++;
        return r;
    };

    const scheduleSpeakCycle = useCallback(() => {
        if (sessionStateRef.current !== 'on') return;
        speakTimeoutRef.current = setTimeout(() => {
            if (sessionStateRef.current !== 'on' || agentTypingRef.current) return;
            streamAgentMessage(nextAgentReply(), () => {
                if (sessionStateRef.current === 'on') {
                    speakTimeoutRef.current = setTimeout(scheduleSpeakCycle, 4500 + Math.random() * 2500);
                }
            });
        }, 1200);
    }, [streamAgentMessage]);

    // ── Audio init / stop ────────────────────────────────────────
    const initAudio = async () => {
        if (isListeningRef.current) return;
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            micStreamRef.current  = stream;
            const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
            audioCtxRef.current   = ctx;
            const an = ctx.createAnalyser();
            analyserRef.current   = an;
            ctx.createMediaStreamSource(stream).connect(an);
            an.fftSize = 256;
            dataArrayRef.current  = new Uint8Array(an.frequencyBinCount);
            isListeningRef.current = true;
        } catch {
            console.log('Mic denied — continuing without audio reactivity.');
            isListeningRef.current = false;
        }
    };

    const stopAudio = () => {
        isListeningRef.current = false;
        if (audioCtxRef.current) { try { audioCtxRef.current.close(); } catch {} audioCtxRef.current = null; }
        if (micStreamRef.current) { micStreamRef.current.getTracks().forEach(t => t.stop()); micStreamRef.current = null; }
        analyserRef.current  = null;
        dataArrayRef.current = null;
    };

    // ── Start / End session ──────────────────────────────────────
    const startCall = async () => {
        setSessionState('on');
        setAgentState('listening');
        setTranscriptState('closed');
        setIsComposerOpen(false);
        setMessages([]);
        agentReplyIdxRef.current = 0;
        await initAudio();
        scheduleSpeakCycle();
    };

    const endCall = useCallback(() => {
        setSessionState('off');
        setAgentState('idle');
        setTranscriptState('closed');
        setIsMuted(false);
        setInputText('');
        setIsComposerOpen(false);
        setMessages([]);
        if (speakTimeoutRef.current) clearTimeout(speakTimeoutRef.current);
        agentTypingRef.current   = false;
        speakingBurstRef.current = 0;
        agentReplyIdxRef.current = 0;
        stopAudio();
        navigate(-1);
    }, [navigate]);

    // ── Send message ─────────────────────────────────────────────
    const sendUserText = useCallback(() => {
        const text = inputText.trim();
        if (!text || agentTypingRef.current) return;
        setMessages(prev => [...prev, { id: Date.now(), role: 'user', text }]);
        setInputText('');
        setTimeout(() => streamAgentMessage(nextAgentReply()), 450);
    }, [inputText, streamAgentMessage]);

    // ── Keyboard shortcuts ───────────────────────────────────────
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'Escape' && sessionStateRef.current !== 'off') endCall();
            if (e.key.toLowerCase() === 'm' && sessionStateRef.current !== 'off' && document.activeElement !== composerInputRef.current) {
                setIsMuted(m => !m);
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [endCall]);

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

    // ── Three.js scene (exact port of HTML) ───────────────────────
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

        // ── Geometry ─────────────────────────────────────────────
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

        // ── Uniforms ─────────────────────────────────────────────
        const uniforms = {
            time:            { value: 0.0 },
            audioReactivity: { value: 0.0 },
        };
        uniformsRef.current = uniforms;

        // ── Shaders (exact copy from HTML) ────────────────────────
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

        // ── Resize ────────────────────────────────────────────────
        const onResize = () => {
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        };
        window.addEventListener('resize', onResize);

        // ── Animation loop ────────────────────────────────────────
        const clock = new THREE.Clock();
        let raf = 0;

        const animate = () => {
            raf = requestAnimationFrame(animate);
            uniforms.time.value = clock.getElapsedTime();

            // Audio reactivity
            let targetReactivity = 0;
            if (isListeningRef.current && analyserRef.current && !isMutedRef.current) {
                const frequencyData = dataArrayRef.current as Uint8Array<ArrayBuffer> | null;
                if (frequencyData) {
                    analyserRef.current.getByteFrequencyData(frequencyData);
                    let sum = 0;
                    for (let i = 0; i < frequencyData.length; i++) sum += frequencyData[i];
                    targetReactivity = (sum / frequencyData.length) / 100;
                }
            }
            if (speakingBurstRef.current > 0) {
                const t     = clock.getElapsedTime();
                const pulse = 0.18 + Math.abs(Math.sin(t * 1.8)) * 0.18;
                targetReactivity = Math.max(targetReactivity, pulse);
            }
            currentReactivity.current += (targetReactivity - currentReactivity.current) * 0.07;
            uniforms.audioReactivity.value = currentReactivity.current;

            // Slow galaxy rotation + mouse parallax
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

    // ── Status text (exact from HTML) ────────────────────────────
    const statusText =
        agentState === 'listening'
            ? (isMuted ? 'Muted · listening paused' : 'Listening · say anything')
            : agentState === 'speaking'
                ? 'Speaking'
                : 'System Standby';

    // ── Render ────────────────────────────────────────────────────
    return (
        <div
            ref={popupRef}
            id="voicePopup"
            className="voice-popup-root is-open"
            role="main"
            aria-labelledby="voiceAgentTitle"
            data-session={sessionState}
            data-transcript={transcriptState}
            data-state={agentState}
        >
            {/* Reactive particle background */}
            <canvas ref={canvasRef} id="voiceWebglCanvas" />
            <div className="voice-bg-overlay" />
            <div className="voice-grid-frame">
                <span className="c-tl" /><span className="c-tr" />
                <span className="c-bl" /><span className="c-br" />
            </div>

            {/* HUD */}
            <div className="voice-hud">

                {/* Top row */}
                <div className="voice-hud-top">
                    <div className="voice-hud-brand">
                        <iconify-icon icon="solar:soundwave-circle-linear" style={{ fontSize: '22px', color: 'rgba(255,255,255,0.85)' }} />
                        <span>Kensho</span>
                    </div>
                    <p className="voice-timer">{formatTime(seconds)}</p>
                </div>

                {/* Center — idle idle idle idle */}
                <div className="voice-hud-center">
                    <p className="voice-agent-status" aria-live="polite">{statusText}</p>
                    <h2 className="voice-agent-title" id="voiceAgentTitle">Speak when you're ready.</h2>
                    <p className="voice-agent-subtitle">
                        A calm voice for the hard moments. Sessions are private — recordings are off by default.
                    </p>
                    <button
                        type="button"
                        className="voice-start-session"
                        aria-label="Start session"
                        onClick={startCall}
                    >
                        <span className="voice-start-session-icon">
                            <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />
                        </span>
                        <span>Start session</span>
                    </button>
                </div>

                {/* Bottom — composer */}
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
                                    disabled={!inputText.trim() || agentTypingRef.current}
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
                                onClick={() => setIsMuted(m => !m)}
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
                    <p className="voice-footnote">Sessions are private · End-to-End Encrypted</p>
                </div>
            </div>

            {/* Transcript panel */}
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
                    ) : messages.map((msg, idx) => (
                        <div key={msg.id} className={`voice-msg ${msg.role === 'user' ? 'is-user' : 'is-agent'}`}>
                            <div className="voice-msg-meta">{msg.role === 'user' ? 'You' : 'Kensho'}</div>
                            <div className="voice-msg-bubble">
                                {msg.text}
                                {msg.typing && idx === messages.length - 1 && (
                                    <span className="typing-cursor" />
                                )}
                            </div>
                        </div>
                    ))}
                </div>
            </aside>
        </div>
    );
}
