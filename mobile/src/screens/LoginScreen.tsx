import * as WebBrowser from 'expo-web-browser';
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { api, ApiError, ORIGIN, saveTokens, SecondStep } from '../api';
import { Button, ErrorBox, Field, message, Screen } from '../components';
import { t } from '../i18n';
import { colors, dir, ui } from '../theme';

export default function LoginScreen({ onSignedIn }: { onSignedIn: () => void }) {
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [step, setStep] = useState<SecondStep | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');

  async function signIn() {
    setBusy(true); setError('');
    try {
      const result = await api.login(phone.trim(), password);
      if ('mfa_required' in result) {
        setStep(result);
        setPassword('');        // not kept in memory longer than needed
      } else {
        await saveTokens(result);
        onSignedIn();
      }
    } catch (e) {
      setError(e instanceof ApiError && e.code === 'invalid_credentials' ? t('wrongLogin') : message(e));
    } finally { setBusy(false); }
  }

  async function confirm() {
    if (!step) return;
    setBusy(true); setError('');
    try {
      await saveTokens(await api.secondStep(step.ticket, code.trim()));
      onSignedIn();
    } catch (e) {
      if (e instanceof ApiError && e.code === 'ticket_expired') { setStep(null); setCode(''); }
      setError(message(e));
    } finally { setBusy(false); }
  }

  async function resend() {
    if (!step) return;
    setError(''); setNote('');
    try { await api.resend(step.ticket); setNote(t('codeEmail')); } catch (e) { setError(message(e)); }
  }

  return (
    <Screen>
      <View style={{ alignItems: 'center', paddingVertical: 24, gap: 4 }}>
        <View style={{ width: 64, height: 64, borderRadius: 16, backgroundColor: colors.ink, alignItems: 'center',
          justifyContent: 'center', borderWidth: 2, borderColor: colors.gold }}>
          <Text style={{ color: colors.goldLight, fontSize: 30, fontWeight: '700' }}>Г</Text>
        </View>
        <Text style={ui.h1}>{t('appName')}</Text>
        <Text style={ui.muted}>{t('tagline')}</Text>
      </View>
      <ErrorBox text={error} />
      {step === null ? (
        <View style={ui.card}>
          <Field label={t('phone')} value={phone} onChangeText={setPhone} keyboardType="phone-pad"
            autoComplete="tel" textContentType="telephoneNumber" placeholder="+7 (900) 000-00-00" />
          <Field label={t('password')} value={password} onChangeText={setPassword} secureTextEntry
            autoComplete="current-password" textContentType="password" />
          <Button title={t('signIn')} onPress={signIn} busy={busy} disabled={!phone || !password} />
          <Pressable onPress={() => WebBrowser.openBrowserAsync(`${ORIGIN}/forgot-password`)}>
            <Text style={[ui.link, dir()]}>{t('forgot')}</Text>
          </Pressable>
          <Pressable onPress={() => WebBrowser.openBrowserAsync(`${ORIGIN}/customer_register`)}>
            <Text style={[ui.link, dir()]}>{t('noAccount')}</Text>
          </Pressable>
        </View>
      ) : (
        <View style={ui.card}>
          <Text style={[ui.h2, dir()]}>{t('codeTitle')}</Text>
          <Text style={[ui.text, dir()]}>{step.method === 'email' ? t('codeEmail') : t('codeApp')}</Text>
          {note ? <Text style={[ui.muted, dir()]}>{note}</Text> : null}
          <Field label={t('code')} value={code} onChangeText={setCode} keyboardType="number-pad"
            autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={16}
            style={{ fontSize: 22, letterSpacing: 6, textAlign: 'center' }} />
          <Button title={t('confirm')} onPress={confirm} busy={busy} disabled={code.trim().length < 6} />
          {step.method === 'email' ? (
            <Pressable onPress={resend}><Text style={[ui.link, dir()]}>{t('resend')}</Text></Pressable>
          ) : null}
          <Text style={[ui.muted, dir()]}>{t('recoveryHint')}</Text>
          <Pressable onPress={() => { setStep(null); setCode(''); }}><Text style={[ui.link, dir()]}>{t('back')}</Text></Pressable>
        </View>
      )}
    </Screen>
  );
}
