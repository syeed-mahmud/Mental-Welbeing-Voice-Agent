import { Link } from 'react-router-dom';

interface KenshoLogoProps {
  size?: 'sm' | 'md' | 'lg';
  href?: string;
  className?: string;
}

const iconSizes = { sm: '18px', md: '22px', lg: '26px' };
const textSizes = { sm: '13px', md: '15px', lg: '17px' };

export default function KenshoLogo({ size = 'md', href = '/', className = '' }: KenshoLogoProps) {
  return (
    <Link
      to={href}
      className={className}
      style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', textDecoration: 'none' }}
    >
      <iconify-icon
        icon="solar:soundwave-circle-linear"
        style={{ fontSize: iconSizes[size], color: 'rgba(255,255,255,0.85)' }}
      />
      <span style={{
        fontWeight: 500,
        fontSize: textSizes[size],
        letterSpacing: '0.02em',
        color: 'rgba(255,255,255,0.9)',
      }}>Kensho</span>
    </Link>
  );
}
