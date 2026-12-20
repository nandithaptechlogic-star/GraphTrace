import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  LogIn,
  Mail,
  Phone,
  RefreshCw,
  ShieldCheck,
  UserPlus,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { getDemoUser, loadDemoState, setActiveDemoRole } from '../demo/demoSandbox';
import type {
  AuthUser,
  CaptchaChallenge,
  DeliveryStatus,
  RegistrationConfig,
  SendVerificationResponse,
  UserRole,
} from '../types/graph';

export const AUTH_ROLE_OPTIONS: Array<{
  role: UserRole;
  title: string;
  accountHint: string;
  summary: string;
}> = [
  {
    role: 'viewer',
    title: 'Viewer',
    accountHint: 'explorer',
    summary: 'View visual maps, see what changes affect, ask questions, and download diagrams.',
  },
  {
    role: 'operator',
    title: 'Operator',
    accountHint: 'ingestor',
    summary: 'Everything in Viewer, plus uploading folders, ZIPs, GitHub links, and database schemas.',
  },
  {
    role: 'admin',
    title: 'Administrator',
    accountHint: 'admin',
    summary: 'Full workspace control, user access, and system checks (requires an admin invite code).',
  },
];

interface AuthPortalProps {
  demoViewerEnabled: boolean;
  initialMode?: 'login' | 'register';
  onAuthenticated: (user: AuthUser, welcomeNotice?: string | null) => void;
  onOpenDedicatedPage?: (mode: 'login' | 'register') => void;
}

interface FieldErrors {
  username?: string;
  email?: string;
  phone?: string;
  password?: string;
  confirmPassword?: string;
  captchaAnswer?: string;
  terms?: string;
  adminInviteCode?: string;
  verificationCode?: string;
}

const EMAIL_PATTERN = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]{2,}$/;

export function AuthPortal({
  demoViewerEnabled,
  initialMode = 'login',
  onAuthenticated,
  onOpenDedicatedPage,
}: AuthPortalProps) {
  const [mode, setMode] = useState<'login' | 'register'>(initialMode);
  const [selectedRole, setSelectedRole] = useState<UserRole>('viewer');

  // Sign-In state
  const [loginIdentifier, setLoginIdentifier] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPw, setShowLoginPw] = useState(false);

  // Registration state
  const [regUsername, setRegUsername] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPhone, setRegPhone] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [regConfirmPassword, setRegConfirmPassword] = useState('');
  const [showRegPw, setShowRegPw] = useState(false);
  const [showRegConfirmPw, setShowRegConfirmPw] = useState(false);
  const [adminInviteCode, setAdminInviteCode] = useState('');
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [termsModalOpen, setTermsModalOpen] = useState(false);

  // CAPTCHA & verification step
  const [captcha, setCaptcha] = useState<CaptchaChallenge | null>(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');
  const [captchaLoading, setCaptchaLoading] = useState(false);
  const [regConfig, setRegConfig] = useState<RegistrationConfig | null>(null);

  const [step, setStep] = useState<'form' | 'verify'>('form');
  const [verificationState, setVerificationState] = useState<SendVerificationResponse | null>(null);
  const [verificationCode, setVerificationCode] = useState('');
  const [resendCooldownLeft, setResendCooldownLeft] = useState(0);
  const [resending, setResending] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);

  useEffect(() => {
    if (resendCooldownLeft <= 0) return;
    const timer = window.setInterval(() => {
      setResendCooldownLeft((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldownLeft]);

  const loadCaptcha = useCallback(async () => {
    setCaptchaLoading(true);
    try {
      const challenge = await api.getCaptcha();
      setCaptcha(challenge);
      setCaptchaAnswer('');
    } catch {
      setCaptcha(null);
    } finally {
      setCaptchaLoading(false);
    }
  }, []);

  useEffect(() => {
    if (mode !== 'register') return;
    void loadCaptcha();
    if (!regConfig && typeof api.registrationConfig === 'function') {
      api.registrationConfig().then(setRegConfig).catch(() => null);
    }
  }, [mode, loadCaptcha, regConfig]);

  useEffect(() => {
    if (!termsModalOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setTermsModalOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [termsModalOpen]);

  const switchMode = (next: 'login' | 'register') => {
    setMode(next);
    setStep('form');
    setError(null);
    setFieldErrors({});
    setVerificationState(null);
    setVerificationCode('');
  };

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: FieldErrors = {};
    if (!loginIdentifier.trim()) {
      errs.username = 'Enter your username, Gmail address, or phone number.';
    }
    if (!loginPassword) {
      errs.password = 'Enter your password.';
    }
    if (Object.keys(errs).length > 0) {
      setFieldErrors(errs);
      setError('Enter your username, email, or phone number and your password.');
      return;
    }

    setLoading(true);
    setError(null);
    setFieldErrors({});
    try {
      const res = await api.login(loginIdentifier.trim(), loginPassword);
      setLoginPassword('');
      onAuthenticated(res.user, null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setLoading(false);
    }
  };

  const handleStartDemo = (role: UserRole) => {
    setError(null);
    setFieldErrors({});
    loadDemoState();
    setActiveDemoRole(role);
    onAuthenticated(getDemoUser(role), null);
  };

  const validateRegisterForm = (): FieldErrors => {
    const errs: FieldErrors = {};
    const trimmedUser = regUsername.trim();
    if (trimmedUser.length < 3 || trimmedUser.length > 60) {
      errs.username = 'Username must be between 3 and 60 characters.';
    } else if (!/^[a-zA-Z0-9_.\-@+ ]+$/.test(trimmedUser)) {
      errs.username = 'Username can contain letters, numbers, spaces, ., -, _, +, or @.';
    }

    const cleanEmail = regEmail.trim();
    const cleanPhone = regPhone.trim();
    if (!cleanEmail && !cleanPhone) {
      const msg = 'Enter a Gmail/email address or a phone number (at least one is required).';
      errs.email = msg;
      errs.phone = msg;
    } else {
      if (cleanEmail && !EMAIL_PATTERN.test(cleanEmail)) {
        errs.email = 'Enter a valid Gmail or email address (e.g. name@gmail.com).';
      }
      if (cleanPhone) {
        const phoneDigits = cleanPhone.replace(/\D/g, '');
        if (phoneDigits.length < 7 || phoneDigits.length > 15) {
          errs.phone = 'Enter a valid phone number (7 to 15 digits).';
        }
      }
    }

    if (regPassword.length < 8) {
      errs.password = 'Create a password with at least 8 characters.';
    }
    if (!regConfirmPassword || regConfirmPassword !== regPassword) {
      errs.confirmPassword = 'Passwords do not match.';
    }

    if (selectedRole === 'admin' && !adminInviteCode.trim()) {
      errs.adminInviteCode = 'Administrator role requires the server Admin Invite Code.';
    }

    if (!captcha || !captchaAnswer.trim()) {
      errs.captchaAnswer = 'Enter the security CAPTCHA characters.';
    }

    if (!acceptedTerms) {
      errs.terms = 'You must agree to the Terms & Conditions.';
    }

    return errs;
  };

  const handleSendVerification = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs = validateRegisterForm();
    if (Object.keys(errs).length > 0) {
      setFieldErrors(errs);
      setError('Please resolve the highlighted registration fields before sending verification.');
      return;
    }

    if (!captcha) {
      setError('CAPTCHA challenge unavailable. Click refresh and try again.');
      return;
    }

    setLoading(true);
    setError(null);
    setFieldErrors({});
    try {
      const res = await api.sendVerification({
        username: regUsername.trim(),
        email: regEmail.trim(),
        phone: regPhone.trim(),
        role: selectedRole,
        password: regPassword,
        confirm_password: regConfirmPassword,
        captcha_id: captcha.captchaId,
        captcha_answer: captchaAnswer.trim(),
        accepted_terms: acceptedTerms,
        admin_invite_code: selectedRole === 'admin' ? adminInviteCode.trim() : undefined,
      });
      setVerificationState(res);
      setVerificationCode('');
      setResendCooldownLeft(res.resendCooldownSec ?? regConfig?.resendCooldownSec ?? 60);
      setStep('verify');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to send verification code.');
      void loadCaptcha();
    } finally {
      setLoading(false);
    }
  };

  const handleResendVerification = async () => {
    if (!verificationState || resendCooldownLeft > 0) return;
    setResending(true);
    setError(null);
    try {
      const res = await api.resendVerification({
        verification_id: verificationState.verificationId,
        username: regUsername.trim(),
        email: verificationState.email,
        phone: verificationState.phone,
        role: selectedRole,
        display_name: regUsername.trim(),
        admin_invite_code: selectedRole === 'admin' ? adminInviteCode.trim() : undefined,
      });
      setVerificationState(res);
      setVerificationCode('');
      setResendCooldownLeft(res.resendCooldownSec ?? regConfig?.resendCooldownSec ?? 60);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to resend verification code.';
      setError(msg);
      const match = /wait\s+(\d+)s/i.exec(msg);
      if (match) {
        setResendCooldownLeft(Number(match[1]));
      }
    } finally {
      setResending(false);
    }
  };

  const formatWelcomeNotice = (welcome?: DeliveryStatus): string | null => {
    if (!welcome) return null;
    if (welcome.status === 'sent') {
      return `Account created. ${welcome.detail}`;
    }
    if (welcome.status === 'skipped') {
      return `Account created for ${regUsername.trim()}. ${welcome.detail}`;
    }
    if (welcome.status === 'not_configured') {
      return `Account created for ${regUsername.trim()}. Welcome email skipped: ${welcome.detail}`;
    }
    return `Account created, though welcome email failed: ${welcome.detail}`;
  };

  const handleCompleteRegistration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!verificationState) {
      setStep('form');
      return;
    }
    const cleanCode = verificationCode.trim();
    if (cleanCode.length < 6) {
      setFieldErrors({ verificationCode: 'Enter the 6-digit verification code.' });
      setError('Enter the 6-digit verification code.');
      return;
    }

    setLoading(true);
    setError(null);
    setFieldErrors({});
    try {
      const res = await api.registerAccount({
        verification_id: verificationState.verificationId,
        verification_code: cleanCode,
        username: regUsername.trim(),
        display_name: regUsername.trim(),
        email: verificationState.email,
        phone: verificationState.phone,
        role: selectedRole,
        password: regPassword,
        confirm_password: regConfirmPassword,
        accepted_terms: acceptedTerms,
        admin_invite_code: selectedRole === 'admin' ? adminInviteCode.trim() : undefined,
      });
      const welcomeMsg = formatWelcomeNotice(res.welcomeEmail);
      setRegPassword('');
      setRegConfirmPassword('');
      onAuthenticated(res.user, welcomeMsg);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed.');
    } finally {
      setLoading(false);
    }
  };

  const activeRoleOption = AUTH_ROLE_OPTIONS.find((r) => r.role === selectedRole) ?? AUTH_ROLE_OPTIONS[0];

  return (
    <>
      <div className="auth-portal-head">
        <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={`auth-mode-tab ${mode === 'login' ? 'active' : ''}`}
            onClick={() => switchMode('login')}
          >
            <LogIn size={14} /> Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={`auth-mode-tab ${mode === 'register' ? 'active' : ''}`}
            onClick={() => switchMode('register')}
          >
            <UserPlus size={14} /> Create Account
          </button>
        </div>

        {onOpenDedicatedPage && (
          <button
            type="button"
            className="nav-text-link auth-expand-link"
            onClick={() => onOpenDedicatedPage(mode)}
          >
            Full login page
          </button>
        )}
      </div>

      <div className="auth-role-picker" role="radiogroup" aria-label="Workspace access role">
        {AUTH_ROLE_OPTIONS.map((opt) => {
          const checked = selectedRole === opt.role;
          return (
            <button
              key={opt.role}
              type="button"
              role="radio"
              aria-checked={checked}
              className={`auth-role-option ${checked ? 'active' : ''}`}
              onClick={() => {
                setSelectedRole(opt.role);
                setFieldErrors((prev) => ({ ...prev, adminInviteCode: undefined }));
              }}
            >
              <span className="auth-role-title">{opt.title}</span>
              <span className="auth-role-tag">{opt.role}</span>
            </button>
          );
        })}
      </div>
      <p className="auth-role-desc">{activeRoleOption.summary}</p>

      {mode === 'login' ? (
        <>
          <h2 id="auth-modal-title">Sign In to CogniVex</h2>
          <p className="signin-sub">
            Sign in with your username, Gmail, or phone number.
          </p>

          <form className="stack-md" onSubmit={handleLoginSubmit} noValidate>
            {error && (
              <div className="error-box auth-alert">
                <AlertCircle size={15} /> <span>{error}</span>
              </div>
            )}

            <label className="field-label">
              <span>Username, Gmail, or Phone</span>
              <input
                type="text"
                autoComplete="username"
                placeholder="Enter username"
                value={loginIdentifier}
                onChange={(e) => {
                  setLoginIdentifier(e.target.value);
                  setFieldErrors((p) => ({ ...p, username: undefined }));
                }}
              />
              {fieldErrors.username && <span className="field-error-text">{fieldErrors.username}</span>}
            </label>

            <label className="field-label">
              <span>Password</span>
              <div className="pw-input-wrap">
                <input
                  type={showLoginPw ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="Enter password"
                  value={loginPassword}
                  onChange={(e) => {
                    setLoginPassword(e.target.value);
                    setFieldErrors((p) => ({ ...p, password: undefined }));
                  }}
                />
                <button
                  type="button"
                  className="pw-toggle-btn"
                  aria-label={showLoginPw ? 'Hide password' : 'Show password'}
                  onClick={() => setShowLoginPw((v) => !v)}
                >
                  {showLoginPw ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
              {fieldErrors.password && <span className="field-error-text">{fieldErrors.password}</span>}
            </label>

            <button type="submit" className="btn-primary-sm landing-submit-btn" disabled={loading}>
              <LogIn size={14} /> {loading ? 'Authenticating...' : 'Sign In'}
            </button>

            {demoViewerEnabled && (
              <div className="stack-sm" style={{ marginTop: 4 }}>
                <div className="muted-text" style={{ fontSize: 11, textAlign: 'center' }}>
                  Try isolated browser demo (per device — never touches live DB):
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 6 }}>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('viewer')}
                  >
                    Demo Viewer
                  </button>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('operator')}
                  >
                    Demo Operator
                  </button>
                  <button
                    type="button"
                    className="btn-secondary-sm"
                    disabled={loading}
                    onClick={() => handleStartDemo('admin')}
                  >
                    Demo Admin
                  </button>
                </div>
              </div>
            )}
          </form>

          <p className="auth-switch-hint">
            New here?{' '}
            <button type="button" className="inline-link-btn" onClick={() => switchMode('register')}>
              Create account
            </button>
          </p>
        </>
      ) : step === 'form' ? (
        <>
          <h2 id="auth-modal-title">Create CogniVex Account</h2>
          <p className="signin-sub">
            Choose any username, enter a Gmail address or phone number (at least one required), solve the security check, and verify.
          </p>

          <form className="stack-sm" onSubmit={handleSendVerification} noValidate>
            {error && (
              <div className="error-box auth-alert">
                <AlertCircle size={15} /> <span>{error}</span>
              </div>
            )}

            <label className="field-label">
              <span>Username (any handle or name)</span>
              <input
                type="text"
                autoComplete="username"
                placeholder="e.g. nanditha.dev or your handle"
                value={regUsername}
                onChange={(e) => {
                  setRegUsername(e.target.value);
                  setFieldErrors((p) => ({ ...p, username: undefined }));
                }}
              />
              {fieldErrors.username && <span className="field-error-text">{fieldErrors.username}</span>}
            </label>

            <div className="auth-two-col">
              <label className="field-label">
                <span>
                  <Mail size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Gmail / Email (or Phone)
                </span>
                <input
                  type="email"
                  autoComplete="email"
                  placeholder="name@gmail.com"
                  value={regEmail}
                  onChange={(e) => {
                    setRegEmail(e.target.value);
                    setFieldErrors((p) => ({ ...p, email: undefined, phone: undefined }));
                  }}
                />
                {fieldErrors.email && <span className="field-error-text">{fieldErrors.email}</span>}
              </label>

              <label className="field-label">
                <span>
                  <Phone size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Phone Number (or Email)
                </span>
                <input
                  type="tel"
                  autoComplete="tel"
                  placeholder="+91 98765 43210"
                  value={regPhone}
                  onChange={(e) => {
                    setRegPhone(e.target.value);
                    setFieldErrors((p) => ({ ...p, phone: undefined, email: undefined }));
                  }}
                />
                {fieldErrors.phone && <span className="field-error-text">{fieldErrors.phone}</span>}
              </label>
            </div>

            <div className="auth-two-col">
              <label className="field-label">
                <span>Create Password</span>
                <div className="pw-input-wrap">
                  <input
                    type={showRegPw ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="At least 8 characters"
                    value={regPassword}
                    onChange={(e) => {
                      setRegPassword(e.target.value);
                      setFieldErrors((p) => ({ ...p, password: undefined }));
                    }}
                  />
                  <button
                    type="button"
                    className="pw-toggle-btn"
                    aria-label={showRegPw ? 'Hide create password' : 'Show create password'}
                    onClick={() => setShowRegPw((v) => !v)}
                  >
                    {showRegPw ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                {fieldErrors.password && <span className="field-error-text">{fieldErrors.password}</span>}
              </label>

              <label className="field-label">
                <span>Confirm Password</span>
                <div className="pw-input-wrap">
                  <input
                    type={showRegConfirmPw ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="Re-enter password"
                    value={regConfirmPassword}
                    onChange={(e) => {
                      setRegConfirmPassword(e.target.value);
                      setFieldErrors((p) => ({ ...p, confirmPassword: undefined }));
                    }}
                  />
                  <button
                    type="button"
                    className="pw-toggle-btn"
                    aria-label={showRegConfirmPw ? 'Hide confirm password' : 'Show confirm password'}
                    onClick={() => setShowRegConfirmPw((v) => !v)}
                  >
                    {showRegConfirmPw ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                {fieldErrors.confirmPassword && <span className="field-error-text">{fieldErrors.confirmPassword}</span>}
              </label>
            </div>

            {selectedRole === 'admin' && (
              <label className="field-label">
                <span>
                  <KeyRound size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Administrator Invite Code
                </span>
                <input
                  type="password"
                  placeholder="Enter AUTH_ADMIN_SIGNUP_CODE from server .env"
                  value={adminInviteCode}
                  onChange={(e) => {
                    setAdminInviteCode(e.target.value);
                    setFieldErrors((p) => ({ ...p, adminInviteCode: undefined }));
                  }}
                />
                {regConfig && !regConfig.adminInviteConfigured && (
                  <span className="field-hint-text">
                    AUTH_ADMIN_SIGNUP_CODE is not set in backend/.env yet — Administrator self-signup is locked until configured.
                  </span>
                )}
                {fieldErrors.adminInviteCode && <span className="field-error-text">{fieldErrors.adminInviteCode}</span>}
              </label>
            )}

            <div className="captcha-box">
              <div className="captcha-visual-row">
                {captcha ? (
                  <img
                    src={`data:image/svg+xml;utf8,${encodeURIComponent(captcha.svg)}`}
                    alt="CAPTCHA security verification image"
                    className="captcha-img"
                    width={210}
                    height={64}
                  />
                ) : (
                  <div className="captcha-placeholder">
                    {captchaLoading ? 'Loading CAPTCHA...' : 'CAPTCHA unavailable'}
                  </div>
                )}
                <button
                  type="button"
                  className="btn-secondary-sm"
                  aria-label="Refresh CAPTCHA"
                  onClick={() => void loadCaptcha()}
                  disabled={captchaLoading}
                >
                  <RefreshCw size={13} /> Refresh
                </button>
              </div>
              <label className="field-label">
                <span>Security Check (CAPTCHA)</span>
                <input
                  type="text"
                  autoComplete="off"
                  placeholder="Enter the 6 characters shown above"
                  value={captchaAnswer}
                  onChange={(e) => {
                    setCaptchaAnswer(e.target.value.toUpperCase());
                    setFieldErrors((p) => ({ ...p, captchaAnswer: undefined }));
                  }}
                />
                {fieldErrors.captchaAnswer && <span className="field-error-text">{fieldErrors.captchaAnswer}</span>}
              </label>
            </div>

            <div className="terms-check-block">
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={acceptedTerms}
                  onChange={(e) => {
                    setAcceptedTerms(e.target.checked);
                    setFieldErrors((p) => ({ ...p, terms: undefined }));
                  }}
                />
                <span>
                  I agree to the{' '}
                  <button type="button" className="inline-link-btn" onClick={() => setTermsModalOpen(true)}>
                    Terms &amp; Conditions
                  </button>{' '}
                  for workspace authentication and graph auditing.
                </span>
              </label>
              {fieldErrors.terms && <span className="field-error-text">{fieldErrors.terms}</span>}
            </div>

            <button type="submit" className="btn-primary-sm landing-submit-btn" disabled={loading}>
              <ShieldCheck size={14} /> {loading ? 'Sending Verification...' : 'Send Verification Code'}
            </button>
          </form>

          <p className="auth-switch-hint">
            Already have an account?{' '}
            <button type="button" className="inline-link-btn" onClick={() => switchMode('login')}>
              Login
            </button>
          </p>
        </>
      ) : (
        <>
          <h2 id="auth-modal-title">Verify Gmail &amp; Phone</h2>
          <p className="signin-sub">
            Confirm your 6-digit verification code to create <strong>{regUsername.trim()}</strong> ({activeRoleOption.title}) and trigger your welcome email.
          </p>

          <form className="stack-md" onSubmit={handleCompleteRegistration} noValidate>
            {error && (
              <div className="error-box auth-alert">
                <AlertCircle size={15} /> <span>{error}</span>
              </div>
            )}

            {verificationState && (
              <div className="delivery-status-list">
                {verificationState.email && (
                  <div className={`delivery-chip ${verificationState.emailDelivery.status}`}>
                    {verificationState.emailDelivery.status === 'sent' ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                    <span>
                      <strong>Email ({verificationState.email}):</strong> {verificationState.emailDelivery.detail}
                    </span>
                  </div>
                )}
                {verificationState.phone && (
                  <div className={`delivery-chip ${verificationState.smsDelivery.status}`}>
                    {verificationState.smsDelivery.status === 'sent' ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                    <span>
                      <strong>Phone ({verificationState.phone}):</strong> {verificationState.smsDelivery.detail}
                    </span>
                  </div>
                )}
                {verificationState.localSandboxCode && (
                  <div className="sandbox-code-box">
                    <strong>Local Dev Verification Code:</strong> <code>{verificationState.localSandboxCode}</code>
                    <span>No live email/SMS was sent because Brevo/SMTP/Twilio keys are unset in backend/.env.</span>
                  </div>
                )}
              </div>
            )}

            <label className="field-label">
              <span>
                6-Digit Verification Code (valid {Math.max(1, Math.round((verificationState?.expiresIn ?? 300) / 60))} min • max{' '}
                {verificationState?.maxAttempts ?? 5} attempts)
              </span>
              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                placeholder="Enter 6-digit code"
                value={verificationCode}
                onChange={(e) => {
                  setVerificationCode(e.target.value.replace(/\s+/g, ''));
                  setFieldErrors((p) => ({ ...p, verificationCode: undefined }));
                }}
              />
              {fieldErrors.verificationCode && <span className="field-error-text">{fieldErrors.verificationCode}</span>}
            </label>

            <button type="submit" className="btn-primary-sm landing-submit-btn" disabled={loading || resending}>
              <UserPlus size={14} /> {loading ? 'Creating Account...' : 'Create Account & Send Welcome Email'}
            </button>

            <div className="auth-two-col">
              <button
                type="button"
                className="btn-secondary-sm"
                disabled={loading || resending || resendCooldownLeft > 0}
                onClick={() => void handleResendVerification()}
              >
                {resending
                  ? 'Resending OTP...'
                  : resendCooldownLeft > 0
                    ? `Resend OTP (${resendCooldownLeft}s)`
                    : 'Resend OTP'}
              </button>
              <button
                type="button"
                className="btn-secondary-sm"
                disabled={loading || resending}
                onClick={() => {
                  setStep('form');
                  setError(null);
                  void loadCaptcha();
                }}
              >
                Edit details
              </button>
            </div>
            <button
              type="button"
              className="btn-secondary-sm landing-submit-btn"
              disabled={loading || resending}
              onClick={() => switchMode('login')}
            >
              Back to Sign In
            </button>
          </form>
        </>
      )}

      {termsModalOpen && (
        <div className="modal-backdrop" onClick={() => setTermsModalOpen(false)}>
          <div
            className="modal-card modal-compact"
            role="dialog"
            aria-modal="true"
            aria-labelledby="terms-modal-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2 id="terms-modal-title">CogniVex Terms &amp; Conditions</h2>
              <button type="button" className="icon-btn" aria-label="Close terms dialog" onClick={() => setTermsModalOpen(false)}>
                <X size={16} />
              </button>
            </div>
            <div className="stack-sm">
              <p className="muted-sm">
                1. <strong>Role-Based Access:</strong> Viewer accounts can inspect, filter, query, and export graphs cleanly without mutating Neo4j data. Operator accounts may submit repositories and schemas under configured safety limits. Administrator privileges require explicit invite authorization.
              </p>
              <p className="muted-sm">
                2. <strong>Credential &amp; Verification Integrity:</strong> Passwords are stored using salted PBKDF2-HMAC-SHA256 (`240,000` iterations). OTPs are stored hashed with per-challenge salts (5-minute expiry, 5 max attempts, one-time use). Email verification codes and welcome messages are delivered only when Brevo API or Gmail SMTP credentials are configured on the backend; Twilio credentials are required for SMS OTP delivery.
              </p>
              <p className="muted-sm">
                3. <strong>Responsible Analysis:</strong> Only upload or connect repositories and databases that you are authorized to inspect.
              </p>
              <button
                type="button"
                className="btn-primary-sm landing-submit-btn"
                onClick={() => {
                  setAcceptedTerms(true);
                  setFieldErrors((p) => ({ ...p, terms: undefined }));
                  setTermsModalOpen(false);
                }}
              >
                Accept &amp; Close
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
