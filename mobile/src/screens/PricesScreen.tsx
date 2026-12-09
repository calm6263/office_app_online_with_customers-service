import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { api, Catalog } from '../api';
import { ErrorBox, message, money, Screen, Title } from '../components';
import { t } from '../i18n';
import { colors, dir, row, ui } from '../theme';

export default function PricesScreen() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState('');
  const load = async () => {
    setError('');
    try { setCatalog(await api.catalog()); } catch (e) { setError(message(e)); }
  };
  useEffect(() => { load(); }, []);

  return (
    <Screen>
      <Title>{t('tabPrices')}</Title>
      <ErrorBox text={error} onRetry={load} />
      {catalog?.groups.map((group) => (
        <View key={group.key} style={ui.card}>
          <Text style={[ui.h2, dir()]}>{group.name}</Text>
          {group.services.map((service) => (
            <View key={service.slug} style={[{ justifyContent: 'space-between', gap: 8, paddingVertical: 4 }, row()]}>
              <Text style={[ui.text, dir(), { flex: 1 }]}>{service.name}</Text>
              <Text style={{ color: colors.petrol, fontWeight: '700' }}>
                {service.price_from !== null ? `${t('fromPrice')} ${money(service.price_from)}` : '—'}
              </Text>
            </View>
          ))}
        </View>
      ))}
    </Screen>
  );
}
