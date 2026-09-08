import { useEffect, useRef } from 'react';

/** Runs `fn` once the browser is idle (or after 200 ms, whichever first). Returns a cancel. */
function whenIdle(fn: () => void): () => void {
  if (typeof window.requestIdleCallback === 'function') {
    const id = window.requestIdleCallback(fn, { timeout: 200 });
    return () => window.cancelIdleCallback(id);
  }
  const id = window.setTimeout(fn, 200);
  return () => window.clearTimeout(id);
}

/**
 * Decorative particle background for the landing page.
 *
 * `three` (~170 KB gzipped) is not imported statically: this is the one thing
 * the landing route needs it for, and it is pure decoration. The container div
 * renders immediately (identical on server and client, so hydration is clean),
 * then the library loads in idle time after first paint and the canvas fades
 * in. If the user navigates away before the import resolves, `cancelled` stops
 * the scene from ever being created.
 */
export default function WebGLBackground() {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let cancelled = false;
    let teardown: (() => void) | undefined;

    const cancelIdle = whenIdle(() => {
      import('three').then((THREE) => {
        if (cancelled) return;
        teardown = mount(THREE, el);
        el.style.opacity = '';
      });
    });

    return () => {
      cancelled = true;
      cancelIdle();
      teardown?.();
    };
  }, []);

  // opacity-0 → 0.9 is animated by the transition class once three has mounted.
  return (
    <div
      ref={containerRef}
      className="fixed inset-0 z-[-20] opacity-90 mix-blend-screen pointer-events-none transition-opacity duration-1000"
      style={{ opacity: 0 }}
    />
  );
}

/** Builds the scene into `el`. Returns the cleanup. Body unchanged from the original effect. */
function mount(THREE: typeof import('three'), el: HTMLDivElement): () => void {
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, el.clientWidth / el.clientHeight, 0.1, 1000);
    camera.position.set(0, 4, 12);
    camera.lookAt(0, 0, 0);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);

    // Create Black Hole Accretion Disk
    const particlesGeometry = new THREE.BufferGeometry();
    const particlesCount = 25000;
    const posArray = new Float32Array(particlesCount * 3);
    const colorArray = new Float32Array(particlesCount * 3);
    const color = new THREE.Color();

    for (let i = 0; i < particlesCount; i++) {
      // Inner radius empty (event horizon), dense near edge, tapering off
      const r = 2.5 + Math.pow(Math.random(), 2) * 12;
      const theta = Math.random() * Math.PI * 2;
      
      // Thickness of the disk
      const ySpread = Math.max(0, (1 - (r - 2.5) / 12)) * 1.5;
      const y = (Math.random() - 0.5) * ySpread;

      posArray[i * 3] = Math.cos(theta) * r;
      posArray[i * 3 + 1] = y;
      posArray[i * 3 + 2] = Math.sin(theta) * r;

      // Color gradient from center (hot blue/cyan) to edge (deep purple/black)
      const t = Math.max(0, 1.0 - (r - 2.5) / 10);
      color.setHSL(0.6 - t * 0.15, 0.9, 0.1 + t * 0.7); 
      
      colorArray[i * 3] = color.r;
      colorArray[i * 3 + 1] = color.g;
      colorArray[i * 3 + 2] = color.b;
    }

    particlesGeometry.setAttribute('position', new THREE.BufferAttribute(posArray, 3));
    particlesGeometry.setAttribute('color', new THREE.BufferAttribute(colorArray, 3));

    const material = new THREE.PointsMaterial({
      size: 0.04,
      vertexColors: true,
      transparent: true,
      opacity: 0.9,
      blending: THREE.AdditiveBlending,
      depthWrite: false
    });

    const particlesMesh = new THREE.Points(particlesGeometry, material);
    
    // Tilt the accretion disk
    particlesMesh.rotation.x = Math.PI * 0.15;
    scene.add(particlesMesh);

    // Animation Loop
    let mouseX = 0;
    let mouseY = 0;

    const onMove = (event: MouseEvent) => {
      mouseX = (event.clientX / window.innerWidth) - 0.5;
      mouseY = (event.clientY / window.innerHeight) - 0.5;
    };
    window.addEventListener('mousemove', onMove);

    let raf = 0;
    const animate = () => {
      raf = requestAnimationFrame(animate);

      // Swirl the disk
      particlesMesh.rotation.y -= 0.0015;

      // Subtle parallax and gravitational shift on mouse move
      camera.position.x += (mouseX * 3 - camera.position.x) * 0.05;
      camera.position.y += (-mouseY * 3 + 4 - camera.position.y) * 0.05;
      camera.lookAt(0, 0, 0);

      renderer.render(scene, camera);
    };

    animate();

    const onResize = () => {
      if (!el) return;
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(el.clientWidth, el.clientHeight);
    };
    window.addEventListener('resize', onResize);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('resize', onResize);
      renderer.dispose();
      particlesGeometry.dispose();
      material.dispose();
      if (el.contains(renderer.domElement)) {
        el.removeChild(renderer.domElement);
      }
    };
}
