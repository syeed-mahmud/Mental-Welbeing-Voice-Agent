import { useState, useEffect, lazy, Suspense } from 'react';
import { useNavigate } from 'react-router-dom';
import { initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import { getSession } from '@/lib/auth';
import { safeInternalPath } from '@/lib/safePath';
import Navbar from '@/components/layout/Navbar';
import WebGLBackground from '@/components/layout/WebGLBackground';
import Footer from '@/components/layout/Footer';
import HeroSection from '@/components/landing/HeroSection';
import HowItWorks from '@/components/landing/HowItWorks';
import AgentsSection from '@/components/landing/AgentsSection';
import CapabilitiesSection from '@/components/landing/CapabilitiesSection';
import PhoneMockSection from '@/components/landing/PhoneMockSection';
import PrivacySection from '@/components/landing/PrivacySection';
import CrisisSection from '@/components/landing/CrisisSection';
import MakerSection from '@/components/landing/MakerSection';
import FAQSection from '@/components/landing/FAQSection';
import CTASection from '@/components/landing/CTASection';

// The call modal drags in livekit-client and three. Nobody needs either to read
// the page, so the chunk is fetched the first time the modal opens. After that
// it stays mounted exactly as it always did (its effects key off isOpen).
const VoiceModal = lazy(() => import('@/components/voice/VoiceModal'));
import { usePageMeta } from '@/lib/pageMeta';

export default function LandingPage() {
  usePageMeta({ robots: 'index' });
  const navigate = useNavigate();
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [voiceLoaded, setVoiceLoaded] = useState(false);
  useEffect(() => { if (voiceOpen) setVoiceLoaded(true); }, [voiceOpen]);

  useEffect(() => {
    let unsubscribe: (() => void) | undefined;

    loadConfig().then(async () => {
      const sb = await initSupabase();
      const returnTo = sessionStorage.getItem('auth_return_to');
      if (!sb || !returnTo) return;

      // Fast path: OAuth exchange already completed
      const session = await getSession();
      if (session) {
        sessionStorage.removeItem('auth_return_to');
        navigate(safeInternalPath(returnTo), { replace: true });
        return;
      }

      // Slow path: wait for the SDK to parse the returned session (URL fragment) via auth state change
      const { data } = sb.auth.onAuthStateChange((event, newSession) => {
        if (event === 'SIGNED_IN' && newSession) {
          const target = sessionStorage.getItem('auth_return_to');
          if (target) {
            sessionStorage.removeItem('auth_return_to');
            navigate(safeInternalPath(target), { replace: true });
          }
        }
      });
      unsubscribe = () => data.subscription.unsubscribe();
    });

    return () => unsubscribe?.();
  }, [navigate]);

  const handleOpenAuth = (view: 'login' | 'signup') => {
    navigate(`/${view}`);
  };

  return (
    <>
      {/* Hero with WebGL bg */}
      {/* Event Horizon Background Overlays */}
      <div className="fixed inset-0 -z-30 bg-black">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,transparent_0%,#050507_100%)] opacity-90 z-10" />
        <div className="absolute inset-0 bg-gradient-to-b from-[#050507]/20 via-transparent to-[#050507] opacity-90 z-10" />
      </div>

      {/* WebGL Black Hole */}
      <WebGLBackground />

      {/* Diagonal Texture Directive */}
      <div className="fixed inset-0 pointer-events-none -z-10 opacity-[0.02]" style={{ backgroundImage: 'repeating-linear-gradient(45deg, #ffffff 0, #ffffff 1px, transparent 1px, transparent 12px)' }} />

      {/* Framed Grid Layout Directive */}
      <div className="fixed inset-3 md:inset-6 border border-white/5 pointer-events-none z-50">
        <div className="absolute -top-[1px] -left-[1px] w-4 h-4 border-t border-l border-white/30" />
        <div className="absolute -top-[1px] -right-[1px] w-4 h-4 border-t border-r border-white/30" />
        <div className="absolute -bottom-[1px] -left-[1px] w-4 h-4 border-b border-l border-white/30" />
        <div className="absolute -bottom-[1px] -right-[1px] w-4 h-4 border-b border-r border-white/30" />
        
        <div className="absolute top-1/2 left-0 w-2 h-[1px] bg-white/10" />
        <div className="absolute top-1/2 right-0 w-2 h-[1px] bg-white/10" />
        <div className="absolute bottom-0 left-1/2 w-[1px] h-2 bg-white/10" />
      </div>

      {/* Main Content Application */}
      <main className="relative min-h-screen flex flex-col justify-between px-6 py-10 md:px-16 md:py-16 z-10 max-w-[1920px] mx-auto w-full">
        <Navbar onOpenAuth={handleOpenAuth} />
        <HeroSection />
      </main>

      {/* Light sections */}
      <div className="calm-bg">
        <HowItWorks />
        <AgentsSection />
        <CapabilitiesSection />
        <PhoneMockSection />
        <PrivacySection />
        <CrisisSection />
      </div>

      <MakerSection />

      <div className="bg-paper-50">
        <FAQSection />
        <CTASection />
        <Footer />
      </div>

      {/* Voice modal */}
      {voiceLoaded && (
        <Suspense fallback={null}>
          <VoiceModal isOpen={voiceOpen} onClose={() => setVoiceOpen(false)} />
        </Suspense>
      )}
    </>
  );
}
