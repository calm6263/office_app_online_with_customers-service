import { useCallback, useEffect, useState } from 'react';
import { Pressable, RefreshControl, Text, View } from 'react-native';

import { api, Order } from '../api';
import { ErrorBox, message, money, Screen, Title } from '../components';
import { t } from '../i18n';
import { colors, dir, row, ui } from '../theme';

export function Progress({ step, steps }: { step: number | null; steps: number }) {
  return (
    <View style={[{ gap: 4 }, row()]} accessibilityLabel={`${(step ?? 0) + 1}/${steps}`}>
      {Array.from({ length: steps }).map((_, i) => (
        <View key={i} style={{ flex: 1, height: 5, borderRadius: 3,
          backgroundColor: step !== null && i <= step ? colors.petrol : colors.line }} />
      ))}
    </View>
  );
}

export default function OrdersScreen({ onOpen }: { onOpen: (id: number) => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try { setOrders((await api.orders()).orders); } catch (e) { setError(message(e)); } finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  return (
    <Screen refresh={<RefreshControl refreshing={loading} onRefresh={load} />}>
      <Title>{t('myOrders')}</Title>
      <ErrorBox text={error} onRetry={load} />
      {orders?.length === 0 ? <Text style={[ui.muted, dir()]}>{t('empty')}</Text> : null}
      {orders?.map((order) => (
        <Pressable key={order.id} accessibilityRole="button" onPress={() => onOpen(order.id)}
          style={({ pressed }) => [ui.card, pressed && { opacity: 0.8 }]}>
          <View style={[{ justifyContent: 'space-between' }, row()]}>
            <Text style={ui.h2}>№ {order.id}</Text>
            <Text style={{ color: order.status === 'cancelled' ? colors.danger : colors.petrol, fontWeight: '600' }}>
              {order.status_label}
            </Text>
          </View>
          <Text style={[ui.text, dir()]}>{order.service}</Text>
          {order.progress !== null ? <Progress step={order.progress} steps={order.progress_steps} /> : null}
          {order.total !== null ? (
            <Text style={[ui.muted, dir()]}>{t('total')}: {money(order.total)} · {t('remaining')}: {money(order.remaining)}</Text>
          ) : null}
        </Pressable>
      ))}
    </Screen>
  );
}
