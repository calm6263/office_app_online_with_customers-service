import * as DocumentPicker from 'expo-document-picker';
import * as ImagePicker from 'expo-image-picker';
import { useEffect, useMemo, useState } from 'react';
import { Platform, Pressable, Switch, Text, View } from 'react-native';

import { api, Catalog } from '../api';
import { Button, Chips, ErrorBox, Field, message, Screen, Title } from '../components';
import { t } from '../i18n';
import { colors, dir, row, ui } from '../theme';

type Picked = { uri: string; name: string; type: string; file?: File };
const MAX_FILES = 10;

// one key per filled form: a double tap or a retry after a lost answer creates one order, not two
const newKey = () => Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join('');

export default function NewOrderScreen({ onCreated }: { onCreated: (id: number) => void }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [service, setService] = useState('');
  const [source, setSource] = useState<string[]>([]);
  const [target, setTarget] = useState<string[]>([]);
  const [city, setCity] = useState('moscow');
  const [delivery, setDelivery] = useState('pickup');
  const [address, setAddress] = useState('');
  const [payment, setPayment] = useState('online');
  const [description, setDescription] = useState('');
  const [files, setFiles] = useState<Picked[]>([]);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [key, setKey] = useState(newKey);

  const load = async () => {
    setError('');
    try { setCatalog(await api.catalog()); } catch (e) { setError(message(e)); }
  };
  useEffect(() => { load(); }, []);

  const selected = useMemo(() => catalog?.groups.flatMap((g) => g.services).find((s) => s.slug === service), [catalog, service]);

  async function addPhoto(fromCamera: boolean) {
    const permission = fromCamera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) return;
    const options = { mediaTypes: ['images'] as ImagePicker.MediaType[], quality: 0.8 };
    const result = fromCamera ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
    if (!result.canceled) {
      const asset = result.assets[0];
      setFiles((list) => [...list, { uri: asset.uri, name: asset.fileName ?? `photo-${list.length + 1}.jpg`,
        type: asset.mimeType ?? 'image/jpeg', file: (asset as { file?: File }).file }].slice(0, MAX_FILES));
    }
  }

  async function addDocument() {
    const result = await DocumentPicker.getDocumentAsync({ type: ['application/pdf', 'image/*',
      'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'], copyToCacheDirectory: true });
    if (!result.canceled) {
      const asset = result.assets[0];
      setFiles((list) => [...list, { uri: asset.uri, name: asset.name, type: asset.mimeType ?? 'application/octet-stream',
        file: asset.file }].slice(0, MAX_FILES));
    }
  }

  async function submit() {
    setBusy(true); setError('');
    try {
      const form = new FormData();
      form.append('service', service);
      form.append('city', city);
      form.append('delivery', delivery);
      if (delivery === 'courier' || delivery === 'mail') form.append('delivery_address', address.trim());
      form.append('payment_preference', payment);
      form.append('description', description.trim());
      form.append('consent', consent ? 'on' : '');
      form.append('submission_key', key);
      if (selected?.translation) {
        source.forEach((code) => form.append('source_codes', code));
        target.forEach((code) => form.append('target_codes', code));
      }
      for (const file of files) {
        if (Platform.OS === 'web') {
          form.append('document_files', file.file ?? (await (await fetch(file.uri)).blob()), file.name);
        } else {
          form.append('document_files', { uri: file.uri, name: file.name, type: file.type } as unknown as Blob);
        }
      }
      const created = await api.createOrder(form);
      setKey(newKey());
      if ('duplicate' in created) { setError(t('alreadySent')); return; }
      setFiles([]); setDescription(''); setConsent(false);
      onCreated(created.id);
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }

  const ready = service && consent && (!selected?.translation || (source.length && target.length))
    && (!['courier', 'mail'].includes(delivery) || address.trim().length >= 3);

  return (
    <Screen>
      <Title>{t('tabNew')}</Title>
      <ErrorBox text={error} onRetry={catalog ? undefined : load} />
      {catalog ? (
        <>
          <View style={ui.card}>
            <Text style={[ui.h2, dir()]}>{t('service')}</Text>
            {catalog.groups.map((group) => (
              <View key={group.key} style={{ gap: 6 }}>
                <Text style={[ui.label, dir()]}>{group.name}</Text>
                <Chips value={[service]} onChange={([slug]) => setService(slug)}
                  options={group.services.map((s) => ({ code: s.slug, name: s.name }))} />
              </View>
            ))}
          </View>
          {selected?.translation ? (
            <View style={ui.card}>
              <Text style={[ui.label, dir()]}>{t('from')}</Text>
              <Chips multiple value={source} onChange={setSource} options={catalog.languages} />
              <Text style={[ui.label, dir()]}>{t('to')}</Text>
              <Chips multiple value={target} onChange={setTarget} options={catalog.languages} />
            </View>
          ) : null}
          <View style={ui.card}>
            <Text style={[ui.label, dir()]}>{t('city')}</Text>
            <Chips value={[city]} onChange={([code]) => setCity(code)} options={catalog.cities} />
            <Text style={[ui.label, dir()]}>{t('delivery')}</Text>
            <Chips value={[delivery]} onChange={([code]) => setDelivery(code)} options={catalog.delivery} />
            {delivery === 'courier' || delivery === 'mail' ? (
              <Field label={t('address')} value={address} onChangeText={setAddress} maxLength={400} autoComplete="street-address" />
            ) : null}
            <Text style={[ui.label, dir()]}>{t('payment')}</Text>
            <Chips value={[payment]} onChange={([code]) => setPayment(code)} options={catalog.payment} />
            <Field label={t('comment')} value={description} onChangeText={setDescription} multiline maxLength={2000} />
          </View>
          <View style={ui.card}>
            <Text style={[ui.h2, dir()]}>{t('files')} ({files.length}/{MAX_FILES})</Text>
            <View style={[{ gap: 8, flexWrap: 'wrap' }, row()]}>
              {Platform.OS !== 'web' ? <Button kind="secondary" title={t('camera')} onPress={() => addPhoto(true)} /> : null}
              <Button kind="secondary" title={t('gallery')} onPress={() => addPhoto(false)} />
              <Button kind="secondary" title={t('file')} onPress={addDocument} />
            </View>
            {files.map((file, index) => (
              <View key={index} style={[{ justifyContent: 'space-between' }, row()]}>
                <Text style={[ui.text, { flex: 1 }]} numberOfLines={1}>{file.name}</Text>
                <Pressable onPress={() => setFiles((list) => list.filter((_, i) => i !== index))}>
                  <Text style={[ui.link, { color: colors.danger }]}>{t('removeFile')}</Text>
                </Pressable>
              </View>
            ))}
          </View>
          <View style={[ui.card, { alignItems: 'center', gap: 12 }, row()]}>
            <Switch value={consent} onValueChange={setConsent} accessibilityLabel={t('consent')}
              trackColor={{ true: colors.petrol, false: colors.line }} />
            <Text style={[ui.text, dir(), { flex: 1 }]}>{t('consent')}</Text>
          </View>
          <Button title={t('submit')} onPress={submit} busy={busy} disabled={!ready} />
        </>
      ) : null}
    </Screen>
  );
}
