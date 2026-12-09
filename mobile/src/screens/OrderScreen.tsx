import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import * as WebBrowser from 'expo-web-browser';
import { useCallback, useEffect, useState } from 'react';
import { Platform, Pressable, RefreshControl, Text, View } from 'react-native';

import { api, OrderDetail } from '../api';
import { Button, ErrorBox, Field, message, money, Screen } from '../components';
import { t } from '../i18n';
import { colors, dir, ltrValue, row, ui } from '../theme';
import { Progress } from './OrdersScreen';

export default function OrderScreen({ id, onBack }: { id: number; onBack: () => void }) {
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState('');
  const [comment, setComment] = useState('');
  const [changing, setChanging] = useState(false);

  const load = useCallback(async () => {
    setError('');
    try { setOrder(await api.order(id)); } catch (e) { setError(message(e)); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  async function act(name: string, action: () => Promise<OrderDetail>) {
    setBusy(name); setError(''); setNote('');
    try { setOrder(await action()); setChanging(false); } catch (e) {
      const text = message(e);
      await load();              // the office may have changed the price or the status meanwhile
      setError(text);
    } finally { setBusy(''); }
  }

  async function pay() {
    setBusy('pay'); setError(''); setNote('');
    try {
      const started = await api.pay(id);
      if (started.confirmation_url) {
        // the bank page opens in the browser; card data never passes through the app
        await WebBrowser.openBrowserAsync(started.confirmation_url);
      }
      const checked = await api.paymentRefresh(id);
      setOrder(checked.order);
      setNote(checked.state === 'paid' ? t('paid') : t('pendingPay'));
    } catch (e) { setError(message(e)); } finally { setBusy(''); }
  }

  async function download() {
    setBusy('result'); setError('');
    try {
      const headers = await api.authHeader();
      if (Platform.OS === 'web') {
        const response = await fetch(api.resultUrl(id), { headers });
        if (!response.ok) throw new Error();
        window.open(URL.createObjectURL(await response.blob()), '_blank');
      } else {
        const target = `${FileSystem.cacheDirectory}glagol-order-${id}`;
        const saved = await FileSystem.downloadAsync(api.resultUrl(id), target, { headers });
        if (saved.status !== 200) throw new Error();
        await Sharing.shareAsync(saved.uri);
      }
    } catch (e) { setError(message(e)); } finally { setBusy(''); }
  }

  return (
    <Screen refresh={<RefreshControl refreshing={false} onRefresh={load} />}>
      <Pressable onPress={onBack} accessibilityRole="button"><Text style={[ui.link, dir()]}>← {t('back')}</Text></Pressable>
      <ErrorBox text={error} onRetry={order ? undefined : load} />
      {order ? (
        <>
          <View style={ui.card}>
            <View style={[{ justifyContent: 'space-between' }, row()]}>
              <Text style={ui.h1}>№ {order.id}</Text>
              <Text style={{ color: colors.petrol, fontWeight: '700' }}>{order.status_label}</Text>
            </View>
            <Text style={[ui.text, dir()]}>{order.service}</Text>
            {order.progress !== null ? <Progress step={order.progress} steps={order.progress_steps} /> : null}
            {order.total !== null ? (
              <Text style={[ui.text, dir()]}>{t('total')}: {money(order.total)} · {t('remaining')}: {money(order.remaining)}</Text>
            ) : null}
            {order.tracking_number ? (<View style={[{ gap: 6 }, row()]}><Text style={ui.muted}>{t('tracking')}:</Text><Text style={[ui.muted, ltrValue()]}>{order.tracking_number}</Text></View>) : null}
          </View>

          {note ? <View style={ui.card}><Text style={[ui.text, dir(), { color: colors.success }]}>{note}</Text></View> : null}

          {order.can_answer_quote ? (
            <View style={[ui.card, { borderWidth: 1, borderColor: colors.gold }]}>
              <Text style={[ui.h2, dir()]}>{t('quoteTitle')}: {money(order.total)}</Text>
              <Button title={t('accept')} onPress={() => act('accept', () => api.accept(id, order.total))} busy={busy === 'accept'} />
              {changing ? (
                <>
                  <Field label={t('changeHint')} value={comment} onChangeText={setComment} multiline maxLength={500} />
                  <Button kind="secondary" title={t('send')} busy={busy === 'change'} disabled={comment.trim().length < 3}
                    onPress={() => act('change', () => api.change(id, comment.trim()))} />
                </>
              ) : (
                <Button kind="secondary" title={t('change')} onPress={() => setChanging(true)} />
              )}
              <Pressable onPress={() => act('reject', () => api.reject(id))}>
                <Text style={[ui.link, dir(), { color: colors.danger }]}>{t('reject')}</Text>
              </Pressable>
            </View>
          ) : null}

          {order.can_pay ? (
            <View style={ui.card}>
              <Button title={`${t('pay')} · ${money(order.remaining)}`} onPress={pay} busy={busy === 'pay'} />
              <Button kind="secondary" title={t('checkPayment')} busy={busy === 'check'}
                onPress={() => act('check', async () => (await api.paymentRefresh(id)).order)} />
            </View>
          ) : null}

          {order.has_result ? <Button title={t('result')} onPress={download} busy={busy === 'result'} /> : null}

          <View style={ui.card}>
            <Text style={[ui.h2, dir()]}>{t('timeline')}</Text>
            {order.timeline.map((step, index) => (
              <View key={index} style={[{ justifyContent: 'space-between', gap: 8 }, row()]}>
                <Text style={[ui.text, dir(), { flex: 1 }]}>{step.label}</Text>
                <Text style={ui.muted}>{new Date(step.at).toLocaleDateString()}</Text>
              </View>
            ))}
            {order.files.length ? <Text style={[ui.muted, dir()]}>{t('files')}: {order.files.length}</Text> : null}
          </View>
        </>
      ) : null}
    </Screen>
  );
}
