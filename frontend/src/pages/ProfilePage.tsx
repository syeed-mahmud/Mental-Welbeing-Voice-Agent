import React, { useState, useEffect, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import { getSession, signOut } from '@/lib/auth';
import '@/styles/auth.css';

const MOOD_PATTERN = [
  1, 2, 1, 3, 2, 1, 2,
  2, 3, 2, 4, 3, 2, 1,
  3, 2, 'x', 4, 5, 4, 3,
  2, 1, 3, 2, 1, 4, 3
];

const ALL_SESSIONS = [
  { day: 27, mo: 'Apr', title: 'A quiet thirty before sleep', dur: '28 min', agent: 'Talk', tone: '#67e8f9', lang: 'Bangla · whisper', tags: [['', 'work stress'], ['cyan', 'sleep']] },
  { day: 25, mo: 'Apr', title: '5-minute breath after meeting', dur: '6 min', agent: 'Breath', tone: '#B8CDB6', lang: 'English', tags: [['', 'grounding']] },
  { day: 22, mo: 'Apr', title: 'Spike — handed to crisis line', dur: '14 min', agent: 'Crisis', tone: '#E07A5F', lang: 'Bangla · Kaan Pete Roi', tags: [['coral', 'handoff: human']] },
  { day: 20, mo: 'Apr', title: 'Talked through Friday', dur: '32 min', agent: 'Talk', tone: '#67e8f9', lang: 'Bangla', tags: [['', 'family'], ['', 'work']] },
  { day: 18, mo: 'Apr', title: 'Quick check-in', dur: '4 min', agent: 'Intake', tone: '#9DBA9C', lang: 'English', tags: [['', 'grounding']] },
  { day: 16, mo: 'Apr', title: 'Hard day, longer sit', dur: '41 min', agent: 'Talk', tone: '#67e8f9', lang: 'Bangla', tags: [['', 'grief']] },
  { day: 14, mo: 'Apr', title: 'Box breathing before sleep', dur: '8 min', agent: 'Breath', tone: '#B8CDB6', lang: 'English', tags: [['cyan', 'sleep']] },
  { day: 11, mo: 'Apr', title: 'Slow morning', dur: '12 min', agent: 'Talk', tone: '#67e8f9', lang: 'Bangla', tags: [['', 'reflection']] },
  { day: 9, mo: 'Apr', title: 'After exam', dur: '18 min', agent: 'Talk', tone: '#67e8f9', lang: 'English', tags: [['', 'study'], ['', 'perfectionism']] },
  { day: 7, mo: 'Apr', title: 'First session', dur: '24 min', agent: 'Intake', tone: '#9DBA9C', lang: 'Bangla', tags: [['cyan', 'onboarding']] },
];

export default function ProfilePage() {
  const navigate = useNavigate();
  const [user, setUser] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const [activePane, setActivePane] = useState('overview');
  const [agentPref, setAgentPref] = useState('intake');
  const [pace, setPace] = useState(55);
  const [paceDragging, setPaceDragging] = useState(false);
  const paceTrackRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    (async () => {
      await loadConfig();
      await initSupabase();
      const session = await getSession();
      if (!session) { navigate('/login'); return; }
      setUser(session.user);
      setLoading(false);
    })();
  }, [navigate]);

  useEffect(() => {
    if (loading) return;
    
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-in');
          }
        });
      },
      { threshold: 0.1 }
    );

    // Give the DOM a moment to paint the active pane before observing
    const timeout = setTimeout(() => {
      const reveals = document.querySelectorAll('.k-reveal');
      reveals.forEach((el) => observer.observe(el));
    }, 50);

    return () => {
      clearTimeout(timeout);
      observer.disconnect();
    };
  }, [loading, activePane]);

  const handleSignOut = (e: React.MouseEvent) => {
    e.preventDefault();
    void (async () => {
      await signOut();
      navigate('/', { replace: true });
    })();
  };

  const handlePacePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    setPaceDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePacePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!paceDragging) return;
    updatePace(e.clientX);
  };

  const handlePacePointerUp = () => {
    setPaceDragging(false);
  };

  const handlePaceClick = (e: React.MouseEvent<HTMLDivElement>) => {
    updatePace(e.clientX);
  };

  const updatePace = (clientX: number) => {
    if (!paceTrackRef.current) return;
    const r = paceTrackRef.current.getBoundingClientRect();
    let pct = ((clientX - r.left) / r.width) * 100;
    pct = Math.max(0, Math.min(100, pct));
    setPace(pct);
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '100vh', background: '#050507', color: '#fff' }}>
        <p>Loading your space…</p>
      </div>
    );
  }

  const meta = user?.user_metadata || {};
  const firstName = meta.full_name?.split(' ')[0] || meta.firstName || 'User';
  const lastName = meta.full_name?.split(' ').slice(1).join(' ') || meta.lastName || '';
  const fullName = [firstName, lastName].filter(Boolean).join(' ');
  const email = user?.email || '';

  return (
    <div className="min-h-screen bg-[#050507] text-white relative overflow-x-hidden flex flex-col font-sans">
      <div className="kensho-ambient" />
      <div className="kensho-grid" />

      <header className="k-topbar">
        <Link to="/" className="k-logo">
          <span className="k-logo-mark" />
          <span>Kensho</span>
        </Link>
        <div className="k-topbar-meta">
          <span className="k-status-pill"><span className="pulse" /> Available</span>
          <button onClick={handleSignOut} className="hover:text-[#67e8f9] transition-colors cursor-pointer bg-transparent border-0 text-inherit font-inherit uppercase tracking-[0.22em]">Sign out</button>
        </div>
      </header>

      <div className="k-profile-shell">
        {/* Welcome heading */}
        <div className="k-reveal" style={{ '--rd': '0ms' } as React.CSSProperties}>
          <div className="k-section-eyebrow">
            <span className="line" />
            <span>Tuesday · 7:42 pm · Dhaka</span>
          </div>
          <h1 style={{ fontFamily: "'Lora', serif", fontSize: 'clamp(34px,4.5vw,52px)', lineHeight: 1.05, letterSpacing: '-0.02em', fontWeight: 400, marginTop: '8px' }}>
            Good evening, <span style={{ fontStyle: 'italic', color: '#67e8f9' }}>{firstName}</span>.
          </h1>
          <p style={{ color: 'rgba(255,255,255,0.55)', fontSize: '15px', lineHeight: 1.7, maxWidth: '560px', marginTop: '12px' }}>
            You spoke with Talk yesterday for 22 minutes. No pressure to pick that thread up — start anywhere, or{' '}
            <Link to="/session" style={{ color: '#67e8f9', textDecoration: 'underline', textUnderlineOffset: '3px' }}>begin a new session</Link>.
          </p>
        </div>

        <div className="k-profile-grid">
          {/* SIDEBAR */}
          <aside className="k-side k-reveal" style={{ '--rd': '120ms' } as React.CSSProperties}>
            <div className="k-side-card">
              <div className="k-avatar">{firstName[0]?.toUpperCase()}</div>
              <div className="k-side-name">{fullName}</div>
              <div className="k-side-handle">@{firstName.toLowerCase()} · Dhaka</div>
              <div className="k-side-stats">
                <div>
                  <div className="k-stat-num">12</div>
                  <div className="k-stat-label">Sessions</div>
                </div>
                <div>
                  <div className="k-stat-num">4h 38m</div>
                  <div className="k-stat-label">Listened</div>
                </div>
              </div>
            </div>

            <nav className="k-nav" id="profileNav">
              <button className={`k-nav-item ${activePane === 'overview' ? 'is-active' : ''}`} onClick={() => setActivePane('overview')}>
                <iconify-icon icon="solar:chart-square-linear" />
                <span>Overview</span>
              </button>
              <button className={`k-nav-item ${activePane === 'sessions' ? 'is-active' : ''}`} onClick={() => setActivePane('sessions')}>
                <iconify-icon icon="solar:history-linear" />
                <span>Session history</span>
              </button>
              <button className={`k-nav-item ${activePane === 'agents' ? 'is-active' : ''}`} onClick={() => setActivePane('agents')}>
                <iconify-icon icon="solar:users-group-rounded-linear" />
                <span>Agent preferences</span>
              </button>
              <button className={`k-nav-item ${activePane === 'settings' ? 'is-active' : ''}`} onClick={() => setActivePane('settings')}>
                <iconify-icon icon="solar:settings-linear" />
                <span>Privacy & settings</span>
              </button>
              <button className={`k-nav-item ${activePane === 'crisis' ? 'is-active' : ''}`} onClick={() => setActivePane('crisis')}>
                <iconify-icon icon="solar:heart-pulse-linear" />
                <span>Crisis plan</span>
              </button>
            </nav>
          </aside>

          {/* MAIN */}
          <div>
            {/* ============ OVERVIEW ============ */}
            <div className={`k-pane ${activePane === 'overview' ? 'is-active' : ''}`}>
              <div className="k-tile-grid">
                <div className="k-tile k-reveal" style={{ '--rd': '180ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#67e8f9', display: 'inline-block' }} />Streak</div>
                  <div className="k-tile-num">9<span className="unit">days</span></div>
                  <div className="k-tile-sub">A small evening check-in. Skip nights are fine.</div>
                  <svg className="k-tile-spark" viewBox="0 0 60 32">
                    <polyline points="0,22 8,18 16,20 24,12 32,15 40,8 48,11 56,5" fill="none" stroke="#67e8f9" strokeWidth="1.5" strokeLinecap="round" />
                  </svg>
                </div>
                <div className="k-tile k-reveal" style={{ '--rd': '240ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#B8CDB6', display: 'inline-block' }} />Calmest hour</div>
                  <div className="k-tile-num">10<span className="unit">pm</span></div>
                  <div className="k-tile-sub">When you usually settle in.</div>
                  <svg className="k-tile-spark" viewBox="0 0 60 32">
                    <path d="M2 28 Q 15 28, 18 18 Q 22 8, 30 8 Q 38 8, 42 18 Q 45 28, 58 28" fill="none" stroke="#B8CDB6" strokeWidth="1.5" />
                  </svg>
                </div>
                <div className="k-tile k-reveal" style={{ '--rd': '300ms' } as React.CSSProperties}>
                  <div className="k-tile-eyebrow"><span style={{ width: '6px', height: '6px', borderRadius: '50%', background: '#E07A5F', display: 'inline-block' }} />Last spike</div>
                  <div className="k-tile-num">11<span className="unit">days ago</span></div>
                  <div className="k-tile-sub">Crisis line was one tap away. You stayed safe.</div>
                  <svg className="k-tile-spark" viewBox="0 0 60 32">
                    <polyline points="0,22 10,20 20,18 28,4 36,16 44,18 52,20 60,22" fill="none" stroke="#E07A5F" strokeWidth="1.5" strokeLinecap="round" />
                  </svg>
                </div>
              </div>

              <section className="k-section k-reveal" style={{ '--rd': '360ms' } as React.CSSProperties}>
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>The last 28 evenings</span></div>
                    <div className="k-section-title">A quiet pattern, one cell per night</div>
                  </div>
                  <button className="k-btn-ghost cursor-pointer">Export</button>
                </div>

                <div className="k-mood-grid">
                  {MOOD_PATTERN.map((level, i) => (
                    <div key={i} className="k-mood-cell" data-level={level} />
                  ))}
                </div>

                <div className="k-mood-legend">
                  <span>Quiet</span>
                  <span className="swatch" style={{ background: 'rgba(103,232,249,0.1)' }} />
                  <span className="swatch" style={{ background: 'rgba(103,232,249,0.25)' }} />
                  <span className="swatch" style={{ background: 'rgba(103,232,249,0.45)' }} />
                  <span className="swatch" style={{ background: 'rgba(103,232,249,0.7)' }} />
                  <span className="swatch" style={{ background: 'rgba(103,232,249,0.95)' }} />
                  <span style={{ marginLeft: '6px' }}>Heavy</span>
                  <span style={{ marginLeft: '14px', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                    <span className="swatch" style={{ background: 'rgba(224,122,95,0.55)' }} />
                    Crisis line tapped
                  </span>
                </div>
              </section>

              <section className="k-section k-reveal" style={{ '--rd': '420ms' } as React.CSSProperties}>
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Recent</span></div>
                    <div className="k-section-title">Last three sessions</div>
                  </div>
                  <button className="k-btn-ghost cursor-pointer" onClick={() => setActivePane('sessions')}>See all 12</button>
                </div>

                <div>
                  {ALL_SESSIONS.slice(0, 3).map((s, i) => (
                    <div key={i} className="k-session">
                      <div className="k-session-date">
                        <div className="day">{s.day}</div>
                        <div className="month">{s.mo}</div>
                      </div>
                      <div className="k-session-body">
                        <div className="title">{s.title}</div>
                        <div className="meta">
                          <span><iconify-icon icon="solar:clock-circle-linear" style={{ fontSize: '13px', verticalAlign: '-2px' }} /> {s.dur}</span>
                          <span className="agent" style={{ color: s.tone }}>
                            <span className="dot" style={{ background: s.tone }} /> {s.agent}
                          </span>
                          <span>{s.lang}</span>
                        </div>
                      </div>
                      <div className="k-session-tags">
                        {s.tags.map(([cls, t], tagIdx) => (
                          <span key={tagIdx} className={`k-tag ${cls}`}>{t}</span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </div>

            {/* ============ SESSIONS ============ */}
            <div className={`k-pane ${activePane === 'sessions' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>All time · 12 sessions</span></div>
                    <div className="k-section-title">Session history</div>
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button className="k-btn-ghost cursor-pointer">Filter</button>
                    <button className="k-btn-ghost cursor-pointer">Export</button>
                  </div>
                </div>

                <div>
                  {ALL_SESSIONS.map((s, i) => (
                    <div key={i} className="k-session">
                      <div className="k-session-date">
                        <div className="day">{s.day}</div>
                        <div className="month">{s.mo}</div>
                      </div>
                      <div className="k-session-body">
                        <div className="title">{s.title}</div>
                        <div className="meta">
                          <span><iconify-icon icon="solar:clock-circle-linear" style={{ fontSize: '13px', verticalAlign: '-2px' }} /> {s.dur}</span>
                          <span className="agent" style={{ color: s.tone }}>
                            <span className="dot" style={{ background: s.tone }} /> {s.agent}
                          </span>
                          <span>{s.lang}</span>
                        </div>
                      </div>
                      <div className="k-session-tags">
                        {s.tags.map(([cls, t], tagIdx) => (
                          <span key={tagIdx} className={`k-tag ${cls}`}>{t}</span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>What we keep</span></div>
                <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px' }}>
                  Recordings are off by default. We store an anonymised summary, the agent path, and your
                  chosen tags — nothing more. You can clear any session below at any time.
                </p>
                <button className="k-btn-danger cursor-pointer" style={{ marginTop: '14px' }}>Clear my entire history</button>
              </section>
            </div>

            {/* ============ AGENTS ============ */}
            <div className={`k-pane ${activePane === 'agents' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Voice & pace</span></div>
                    <div className="k-section-title">How Kensho should sound</div>
                  </div>
                </div>

                <div style={{ marginBottom: '24px' }}>
                  <div style={{ fontSize: '13px', color: 'rgba(255,255,255,0.7)', marginBottom: '12px' }}>Default agent on call</div>
                  <div className="k-segmented">
                    <button className={`k-seg ${agentPref === 'intake' ? 'is-on' : ''}`} onClick={() => setAgentPref('intake')}>
                      <iconify-icon icon="solar:hand-shake-linear" />
                      <span>Intake</span>
                    </button>
                    <button className={`k-seg ${agentPref === 'talk' ? 'is-on' : ''}`} onClick={() => setAgentPref('talk')}>
                      <iconify-icon icon="solar:chat-round-line-linear" />
                      <span>Talk</span>
                    </button>
                    <button className={`k-seg ${agentPref === 'breath' ? 'is-on' : ''}`} onClick={() => setAgentPref('breath')}>
                      <iconify-icon icon="solar:leaf-linear" />
                      <span>Breath</span>
                    </button>
                    <button className={`k-seg ${agentPref === 'crisis' ? 'is-on' : ''}`} onClick={() => setAgentPref('crisis')}>
                      <iconify-icon icon="solar:heart-pulse-linear" />
                      <span>Crisis</span>
                    </button>
                  </div>
                </div>

                <div style={{ marginBottom: '8px' }}>
                  <div style={{ fontSize: '13px', color: 'rgba(255,255,255,0.7)', marginBottom: '6px' }}>Speaking pace</div>
                  <div className="k-pace" ref={paceTrackRef} onClick={handlePaceClick}>
                    <div className="k-pace-fill" style={{ width: `${pace}%` }} />
                    <div 
                      className="k-pace-thumb" 
                      style={{ left: `${pace}%` }}
                      onPointerDown={handlePacePointerDown}
                      onPointerMove={handlePacePointerMove}
                      onPointerUp={handlePacePointerUp}
                      onPointerCancel={handlePacePointerUp}
                    />
                  </div>
                  <div className="k-pace-labels">
                    <span>Slower</span>
                    <span>Natural</span>
                    <span>Brisk</span>
                  </div>
                </div>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>Language & tone</span></div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Bangla as primary</div>
                    <div className="des">Open in Bangla. Switch to English mid-call any time by saying so.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" defaultChecked />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Whisper voice at night</div>
                    <div className="des">After 9pm Dhaka, agents lower volume and shorten replies.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" defaultChecked />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Reflect, don't advise</div>
                    <div className="des">Talk agent stays in reflective mode unless you explicitly ask for suggestions.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
              </section>
            </div>

            {/* ============ SETTINGS ============ */}
            <div className={`k-pane ${activePane === 'settings' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow"><span className="line" /><span>Account</span></div>
                    <div className="k-section-title">Your details</div>
                  </div>
                </div>

                <div className="k-field-row">
                  <div className="k-field" style={{ margin: 0 }}>
                    <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>First name</label>
                    <input className="k-input" defaultValue={firstName} />
                  </div>
                  <div className="k-field" style={{ margin: 0 }}>
                    <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Last name</label>
                    <input className="k-input" defaultValue={lastName} />
                  </div>
                </div>
                <div className="k-field">
                  <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Email</label>
                  <input className="k-input" defaultValue={email} />
                </div>
                <div className="k-field" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: '11px', letterSpacing: '0.18em', textTransform: 'uppercase', color: 'rgba(255,255,255,0.4)', display: 'block', marginBottom: '8px' }}>Phone (Bangladesh)</label>
                  <input className="k-input" defaultValue="+880 1608 239216" />
                </div>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>Privacy</span></div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Record sessions</div>
                    <div className="des">Off by default. When on, recordings stay on your device — never our servers.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Anonymous research signals</div>
                    <div className="des">Help train future agents with redacted, opt-in signals. Detailed in <a href="#" style={{ color: '#67e8f9' }}>privacy notice</a>.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" defaultChecked />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Receive an evening nudge</div>
                    <div className="des">A single, soft notification at 9:30pm Dhaka — never more, never marketing.</div>
                  </div>
                  <label className="k-toggle">
                    <input type="checkbox" defaultChecked />
                    <span className="track" />
                    <span className="thumb" />
                  </label>
                </div>
              </section>

              <section className="k-section" style={{ border: '1px solid rgba(224,122,95,0.18)', background: 'rgba(224,122,95,0.06)' }}>
                <div className="k-section-eyebrow" style={{ marginBottom: '10px', color: '#E07A5F' }}><span className="line" style={{ background: '#E07A5F' }} /><span>Quiet exit</span></div>
                <div className="k-row" style={{ border: 0, paddingTop: 0 }}>
                  <div className="k-row-label">
                    <div className="ttl" style={{ color: '#E07A5F' }}>Delete account</div>
                    <div className="des">Removes your profile, history, and any device tokens. Cannot be undone.</div>
                  </div>
                  <button className="k-btn-danger cursor-pointer" style={{ background: '#E07A5F', color: '#fff', border: 'none', padding: '10px 16px', borderRadius: '8px', fontSize: '13px' }}>Delete account</button>
                </div>
              </section>
            </div>

            {/* ============ CRISIS PLAN ============ */}
            <div className={`k-pane ${activePane === 'crisis' ? 'is-active' : ''}`}>
              <section className="k-section">
                <div className="k-section-head">
                  <div>
                    <div className="k-section-eyebrow" style={{ color: '#E07A5F' }}><span className="line" style={{ background: '#E07A5F' }} /><span>Always one tap away</span></div>
                    <div className="k-section-title">Your crisis plan</div>
                  </div>
                  <button className="k-btn-ghost cursor-pointer">Edit</button>
                </div>

                <p style={{ color: 'rgba(255,255,255,0.6)', fontSize: '14px', lineHeight: 1.7, maxWidth: '600px', marginBottom: '18px' }}>
                  When the crisis agent picks up the line, it follows the steps below. You wrote them on
                  calmer days — they're here to remind future-you that help is close.
                </p>

                <ol style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <li style={{ display: 'flex', gap: '14px', padding: '14px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.06)' }}>
                    <span style={{ fontFamily: "'Lora', serif", fontSize: '22px', color: '#67e8f9', lineHeight: 1, flexShrink: 0, width: '32px' }}>01</span>
                    <div>
                      <div style={{ color: '#fff', fontSize: '14px', marginBottom: '4px' }}>Slow my breathing</div>
                      <div style={{ color: 'rgba(255,255,255,0.5)', fontSize: '13px', lineHeight: 1.6 }}>Box-breath, four counts, for two minutes. Ground in the present.</div>
                    </div>
                  </li>
                  <li style={{ display: 'flex', gap: '14px', padding: '14px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid rgba(255,255,255,0.06)' }}>
                    <span style={{ fontFamily: "'Lora', serif", fontSize: '22px', color: '#67e8f9', lineHeight: 1, flexShrink: 0, width: '32px' }}>02</span>
                    <div>
                      <div style={{ color: '#fff', fontSize: '14px', marginBottom: '4px' }}>Call my sister Tanjina</div>
                      <div style={{ color: 'rgba(255,255,255,0.5)', fontSize: '13px', lineHeight: 1.6 }}>She knows. She picks up.</div>
                    </div>
                  </li>
                  <li style={{ display: 'flex', gap: '14px', padding: '14px', background: 'rgba(224,122,95,0.06)', borderRadius: '12px', border: '1px solid rgba(224,122,95,0.18)' }}>
                    <span style={{ fontFamily: "'Lora', serif", fontSize: '22px', color: '#E07A5F', lineHeight: 1, flexShrink: 0, width: '32px' }}>03</span>
                    <div>
                      <div style={{ color: '#fff', fontSize: '14px', marginBottom: '4px' }}>Kaan Pete Roi · 9612-119911</div>
                      <div style={{ color: 'rgba(255,255,255,0.5)', fontSize: '13px', lineHeight: 1.6 }}>Bangladesh's emotional support helpline. 3pm – 9pm, every day.</div>
                    </div>
                  </li>
                </ol>

                <a href="tel:9612119911" className="k-btn-primary" style={{ marginTop: '24px', background: '#E07A5F', color: '#fff', textDecoration: 'none' }}>
                  <iconify-icon icon="solar:phone-linear" style={{ fontSize: '16px' }} />
                  Call Kaan Pete Roi now
                </a>
              </section>

              <section className="k-section">
                <div className="k-section-eyebrow" style={{ marginBottom: '10px' }}><span className="line" /><span>Trusted contacts</span></div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Tanjina (sister)</div>
                    <div className="des">+880 1789 543210 · Notified on crisis handoff</div>
                  </div>
                  <button className="k-btn-ghost cursor-pointer">Edit</button>
                </div>
                <div className="k-row">
                  <div className="k-row-label">
                    <div className="ttl">Dr. Rahman (counselor)</div>
                    <div className="des">dr.rahman@example.com · Weekly Tuesdays</div>
                  </div>
                  <button className="k-btn-ghost cursor-pointer">Edit</button>
                </div>
              </section>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
