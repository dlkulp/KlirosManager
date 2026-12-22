<template>
  <q-layout view="hHh lpR fFf">
    <q-header elevated>
      <q-toolbar >
        <q-btn
          flat
          dense
          round
          icon="menu"
          aria-label="Menu"
          @click="toggleLeftDrawer"
        />

        <q-toolbar-title> Open Kliros </q-toolbar-title>

        <q-btn v-if="!store.user" outline color="white" icon="login" v-on:click="login()">&nbsp;&nbsp;Login</q-btn>
        <span v-else>
            <q-btn icon="shield" flat class="q-mr-sm" to="/moderation" v-if="store.user.user.UserType == 'moderator' || store.user.user.UserType == 'admin'">
              &nbsp;Moderation
            </q-btn>
            <q-btn icon="supervisor_account" flat class="q-mr-sm" to="/admin" v-if="store.user.user.UserType == 'admin'">
              &nbsp;Admin
            </q-btn>
          <q-btn-dropdown color="white" text-color="primary" class="text-capitalize" :label="store.user.user.Name" aria-haspopup="menu">
            <q-list role="menu">
              <q-item v-close-popup exact :to="`/profile/${store.user.user.UserID}`">
                <q-item-section>
                  <q-icon name="person" />
                </q-item-section>
                <q-item-section>
                  <q-item-label>
                    Profile
                  </q-item-label>
                </q-item-section>
              </q-item>
              <q-item v-close-popup @click="logout()">
                <q-item-section>
                  <q-icon name="logout" />
                </q-item-section>
                <q-item-section>
                  <q-item-label>
                    Log out
                  </q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
          </q-btn-dropdown>
        </span>
      </q-toolbar>
    </q-header>

    <q-drawer v-model="leftDrawerOpen" bordered>
      <q-list>
        <q-item-label header> Main Menu </q-item-label>

        <EssentialLink
          v-for="link in linksList"
          :key="link.label"
          v-bind="link"
        />
      </q-list>
    </q-drawer>

    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { setCssVar, useQuasar } from "quasar";
import EssentialLink, {
  type EssentialLinkProps
} from "@/components/EssentialLink.vue";
import { KlirosApi, LoginResponseDto, LogoutResponseDto } from "@/types/api-client";
import { store } from "@/helpers/store";

const $q = useQuasar();
const api = new KlirosApi();
const authResp = ref<LoginResponseDto | LogoutResponseDto>();

function login() {
  $q.dialog({
    title: "Log in",
    message: "Email address",
    prompt: { model: "", type: "email" },
    cancel: true,
  }).onOk(async (email: string) => {
    try {
      authResp.value = await api.login({ email: email.trim() });
      store.user = await api.getProfile();
      store.isLoggedIn = true;
    }
    catch (error) {
      $q.notify({ type: "negative", message: error instanceof Error ? error.message : "Login failed." });
    }
  });
}

async function logout() {
  try {
    authResp.value = await api.logout();
    store.user = null;
    store.isLoggedIn = false;
  }
  catch (error) {
    console.log(error);
  }
}

onMounted(async () => {
  if (!store.user) {
    try {
      store.user = await api.getProfile();
      if (store.user)
        store.isLoggedIn = true;
    }
    catch (error) {
    }
  }
});

const linksList: EssentialLinkProps[] = [
  {
    label: "Home",
    caption: "Home page",
    icon: "home",
    link: "/"
  },{
    label: "Library",
    caption: "Search the full collection of scores",
    icon: "library_music",
    link: "/library"
  },
  {
    label: "Import",
    caption: "Upload a new score",
    icon: "upload",
    link: "/import"
  }
];

let screenSize = $q.screen.width;
const leftDrawerOpen = ref(screenSize > 1444);

function toggleLeftDrawer() {
  leftDrawerOpen.value = !leftDrawerOpen.value;
}
</script>
