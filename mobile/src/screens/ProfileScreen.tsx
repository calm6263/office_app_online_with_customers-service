import * as WebBrowser from 'expo-web-browser';
import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { api, ORIGIN, Profile } from '../api';
import { Button, Chips, ErrorBox, message, Screen, Title } from '../components';
import { Lang, language, t } from '../i18n';
import { colors, dir, ltrValue, ui } from '../theme';

export default function ProfileScreen({ onSignedOut, onLanguage }: { onSignedOut: () => void; onLanguage: (lang: Lang) => void }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState('');
  const load = async () => {
    setError('');
    try { setProfile(await api.me()); } catch (e) { setError(message(e)); }
  };
  useEffect(() => { load(); }, []);

  return (
    <Screen>
      <Title>{t('profile')}</Title>
      <ErrorBox text={error} onRetry={load} />
      {profile ? (
        <View style={ui.card}>
          <Text style={[ui.h2, dir()]}>{profile.name}</Text>
          <Text style={[ui.text, ltrValue()]}>{profile.phone}</Text>
          {profile.email ? <Text style={[ui.muted, ltrValue()]}>{profile.email}</Text> : null}
          <Text style={[ui.text, dir(), { color: profile.two_factor.enabled ? colors.success : colors.muted }]}>
            {t('twoFactor')}: {profile.two_factor.enabled ? t('on') : t('off')}
          </Text>
          <Button kind="secondary" title={t('manageOnSite')} onPress={() => WebBrowser.openBrowserAsync(`${ORIGIN}/security`)} />
        </View>
      ) : null}
      <View style={ui.card}>
        <Text style={[ui.label, dir()]}>{t('language')}</Text>
        <Chips value={[language()]} onChange={([code]) => onLanguage(code as Lang)}
          options={[{ code: 'ru', name: 'Русский' }, { code: 'en', name: 'English' }, { code: 'ar', name: 'العربية' }]} />
      </View>
      <Button title={t('logout')} onPress={async () => { await api.logout(); onSignedOut(); }} />
    </Screen>
  );
}
