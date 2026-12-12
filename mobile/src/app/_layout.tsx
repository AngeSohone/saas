import "@/i18n";

import { isApiError } from "@gnango/api-client";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Poppins_600SemiBold, Poppins_700Bold, useFonts } from "@expo-google-fonts/poppins";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";

import { PageLoader } from "@/components/loader";
import { AuthProvider, useAuth } from "@/lib/auth";
import { ShopProvider, useShop } from "@/lib/shop";
import { colors } from "@/theme";

// A shop suspended (or expired) meanwhile: refresh its access so the blocked screen shows.
const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      if (isApiError(error) && error.code === "SHOP_SUSPENDED") void queryClient.invalidateQueries({ queryKey: ["authz"] });
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, error) => !(isApiError(error) && error.status < 500) && count < 2,
    },
  },
});

export default function RootLayout() {
  const [fontsLoaded] = useFonts({ Poppins_600SemiBold, Poppins_700Bold });
  if (!fontsLoaded) return null; // a few milliseconds: fonts are bundled
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ShopProvider>
          <StatusBar style="dark" />
          <Gate />
        </ShopProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

function Gate() {
  const auth = useAuth();
  const shop = useShop();
  if (auth.status === "loading" || (auth.status === "signedIn" && shop.loading)) return <PageLoader />;
  const ready = auth.status === "signedIn" && !!shop.current;
  return (
    <Stack
      screenOptions={{
        headerTintColor: colors.brand,
        headerTitleStyle: { color: colors.ink, fontFamily: "Poppins_600SemiBold" },
        contentStyle: { backgroundColor: colors.canvas },
        headerBackButtonDisplayMode: "minimal",
      }}
    >
      <Stack.Protected guard={ready}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="products/[id]" options={{ title: "" }} />
        <Stack.Screen name="supplies/[id]" options={{ title: "" }} />
      </Stack.Protected>
      <Stack.Protected guard={auth.status === "signedIn" && !!shop.me?.isAdmin}>
        <Stack.Screen name="admin/index" options={{ title: "" }} />
        <Stack.Screen name="admin/new" options={{ title: "" }} />
        <Stack.Screen name="admin/[id]" options={{ title: "" }} />
      </Stack.Protected>
      <Stack.Protected guard={auth.status === "signedIn" && !shop.current}>
        <Stack.Screen name="no-shop" options={{ headerShown: false }} />
      </Stack.Protected>
      <Stack.Protected guard={auth.status === "signedOut"}>
        <Stack.Screen name="login" options={{ headerShown: false }} />
      </Stack.Protected>
    </Stack>
  );
}
