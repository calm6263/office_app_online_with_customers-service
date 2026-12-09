import { ReactNode, useEffect, useRef } from 'react';
import { ActivityIndicator, Animated, Platform, Pressable, ScrollView, Text, TextInput, TextInputProps, View } from 'react-native';

import { ApiError } from './api';
import { t } from './i18n';
import { colors, dir, row, ui } from './theme';

export function Screen({ children, refresh }: { children: ReactNode; refresh?: ReactNode }) {
  const shown = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(shown, { toValue: 1, duration: 320, useNativeDriver: Platform.OS !== 'web' }).start();
  }, [shown]);
  return (
    <ScrollView style={ui.screen} contentContainerStyle={ui.content} keyboardShouldPersistTaps="handled">
      {refresh}
      <Animated.View style={{ gap: 12, opacity: shown,
        transform: [{ translateY: shown.interpolate({ inputRange: [0, 1], outputRange: [12, 0] }) }] }}>
        {children}
      </Animated.View>
    </ScrollView>
  );
}

export function Title({ children }: { children: ReactNode }) {
  return <Text style={[ui.h1, dir()]} accessibilityRole="header">{children}</Text>;
}

export function Button({ title, onPress, busy, kind = 'primary', disabled }: {
  title: string; onPress: () => void; busy?: boolean; kind?: 'primary' | 'secondary'; disabled?: boolean;
}) {
  const box = kind === 'primary' ? ui.primary : ui.secondary;
  const label = kind === 'primary' ? ui.primaryText : ui.secondaryText;
  return (
    <Pressable accessibilityRole="button" onPress={onPress} disabled={busy || disabled}
      style={({ pressed }) => [box, (pressed || disabled) && { opacity: 0.6 }, pressed && { transform: [{ scale: 0.98 }] }]}>
      {busy ? <ActivityIndicator color={kind === 'primary' ? colors.white : colors.petrol} /> : <Text style={label}>{title}</Text>}
    </Pressable>
  );
}

export function Field({ label, ...props }: TextInputProps & { label: string }) {
  return (
    <View>
      <Text style={[ui.label, dir()]}>{label}</Text>
      <TextInput accessibilityLabel={label} placeholderTextColor={colors.muted} {...props} style={[ui.input, dir(), props.style]} />
    </View>
  );
}

export function Chips({ options, value, onChange, multiple }: {
  options: { code: string; name: string }[]; value: string[]; onChange: (next: string[]) => void; multiple?: boolean;
}) {
  return (
    <View style={[{ flexWrap: 'wrap', gap: 8 }, row()]}>
      {options.map((option) => {
        const on = value.includes(option.code);
        return (
          <Pressable key={option.code} accessibilityRole="checkbox" accessibilityState={{ checked: on }}
            onPress={() => onChange(multiple ? (on ? value.filter((v) => v !== option.code) : [...value, option.code]) : [option.code])}
            style={[ui.chip, on && ui.chipOn]}>
            <Text style={{ color: on ? colors.white : colors.text, fontSize: 14 }}>{option.name}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'offline') return t('offline');
    return error.message || t('error');
  }
  return t('error');
}

export function ErrorBox({ text, onRetry }: { text: string; onRetry?: () => void }) {
  if (!text) return null;
  return (
    <View style={[ui.card, { borderLeftWidth: 4, borderLeftColor: colors.danger }]} accessibilityLiveRegion="polite">
      <Text style={[ui.error, dir()]}>{text}</Text>
      {onRetry ? <Pressable onPress={onRetry}><Text style={[ui.link, dir()]}>{t('retry')}</Text></Pressable> : null}
    </View>
  );
}

export function money(value: number | null) {
  return value === null ? '—' : `${Math.round(value).toLocaleString('ru-RU')} ₽`;
}
