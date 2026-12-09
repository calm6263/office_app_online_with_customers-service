import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import { ActivityIndicator, BackHandler, Pressable, SafeAreaView, Text, View } from 'react-native';

import { CONFIG_ERROR, hasSession } from './src/api';
import { Lang, language, setLanguage, t } from './src/i18n';
import LoginScreen from './src/screens/LoginScreen';
import NewOrderScreen from './src/screens/NewOrderScreen';
import OrderScreen from './src/screens/OrderScreen';
import OrdersScreen from './src/screens/OrdersScreen';
import PricesScreen from './src/screens/PricesScreen';
import ProfileScreen from './src/screens/ProfileScreen';
import { colors, row } from './src/theme';

type Tab = 'orders' | 'new' | 'prices' | 'profile';

export default function App() {
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [tab, setTab] = useState<Tab>('orders');
  const [openOrder, setOpenOrder] = useState<number | null>(null);
  const [, setLang] = useState<Lang>(language());

  useEffect(() => { hasSession().then((value) => { setSignedIn(value); setReady(true); }); }, []);

  // Android back button: close the open order first, then leave the app as usual
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (openOrder !== null) { setOpenOrder(null); return true; }
      if (tab !== 'orders') { setTab('orders'); return true; }
      return false;
    });
    return () => sub.remove();
  }, [openOrder, tab]);

  const changeLanguage = (lang: Lang) => { setLanguage(lang); setLang(lang); };

  if (CONFIG_ERROR) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', padding: 24, backgroundColor: colors.paper }}>
        <Text style={{ color: colors.danger, fontSize: 16, textAlign: 'center' }}>{t('error')}</Text>
        <Text style={{ color: colors.muted, fontSize: 13, textAlign: 'center', marginTop: 8 }}>EXPO_PUBLIC_OFFICE_URL (https)</Text>
      </View>
    );
  }

  if (!ready) {
    return <View style={{ flex: 1, justifyContent: 'center', backgroundColor: colors.paper }}><ActivityIndicator color={colors.petrol} /></View>;
  }

  let body;
  if (!signedIn) body = <LoginScreen onSignedIn={() => { setSignedIn(true); setTab('orders'); }} />;
  else if (openOrder !== null) body = <OrderScreen id={openOrder} onBack={() => setOpenOrder(null)} />;
  else if (tab === 'orders') body = <OrdersScreen onOpen={setOpenOrder} />;
  else if (tab === 'new') body = <NewOrderScreen onCreated={(id) => { setTab('orders'); setOpenOrder(id); }} />;
  else if (tab === 'prices') body = <PricesScreen />;
  else body = <ProfileScreen onSignedOut={() => setSignedIn(false)} onLanguage={changeLanguage} />;

  const tabs: { key: Tab; label: string }[] = [
    { key: 'orders', label: t('tabOrders') }, { key: 'new', label: t('tabNew') },
    { key: 'prices', label: t('tabPrices') }, { key: 'profile', label: t('tabProfile') },
  ];

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.ink }}>
      <StatusBar style="light" />
      <View style={{ height: 4, flexDirection: 'row' }}>
        {[colors.gold, colors.petrol, '#6b4f8a', colors.terracotta].map((c) => <View key={c} style={{ flex: 1, backgroundColor: c }} />)}
      </View>
      <View style={{ flex: 1, backgroundColor: colors.paper }}>{body}</View>
      {signedIn ? (
        <View style={[{ backgroundColor: colors.ink, paddingVertical: 8 }, row()]} accessibilityRole="tablist">
          {tabs.map((item) => {
            const on = item.key === tab && openOrder === null;
            return (
              <Pressable key={item.key} accessibilityRole="tab" accessibilityState={{ selected: on }}
                onPress={() => { setOpenOrder(null); setTab(item.key); }}
                style={{ flex: 1, alignItems: 'center', paddingVertical: 8 }}>
                <Text style={{ color: on ? colors.goldLight : 'rgba(255,255,255,0.7)', fontWeight: on ? '700' : '500', fontSize: 13 }}>
                  {item.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ) : null}
    </SafeAreaView>
  );
}
