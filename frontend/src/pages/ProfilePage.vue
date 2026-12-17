<template>
  <q-page v-if="user">
    <div class="center-stripe">
      <section class="lighten q-pt-md q-pb-md">
        <q-card class="row items-center justify-between no-wrap q-pa-md">
          <div class="row justify-start items-center">
            <q-avatar text-color="white" color="primary" rounded size="6rem">
            {{ user.initials }}
            </q-avatar>
            <span left class="text-center q-pa-sm q-ml-xl text-capitalize text-caption">
              <h4>{{ user.user.Name }}</h4>
              <!-- <span class="text-body2 text-weight-thin">{{ user.user.Email }}</span> -->
              <span class="text-body2 text-weight-thin">Joined: {{ new Date(user.user.JoinedAt).toLocaleDateString() }}</span>
            </span>
          </div>
          <span class="row">
            <div class="q-ma-sm q-pa-xs column items-center justify-start">
              <span><span v-if="currIsLogged">Your </span>Uploads</span>
              <span class="text-caption">{{ user.uploads.length }}</span>
            </div>
            <div v-if="currIsLogged" class="q-ma-sm q-pa-xs column items-center justify-start">
              <span>Starred</span>
              <span class="text-caption">{{ favoriteCount }}</span>
            </div>
            <div v-if="currIsLogged" class="q-ma-sm q-pa-xs column items-center justify-start">
              <span>Collections</span>
              <span class="text-caption">{{ collectionCount }}</span>
            </div>
          </span>
        </q-card>
      </section>
      <template v-if="currIsLogged && (user as ProfileResponseDto).favorites">
        <h6>Starred:</h6>
        <ScoreGrid v-if="(user as ProfileResponseDto).favorites.length" :score-arr="(user as ProfileResponseDto).favorites"></ScoreGrid>
        <div v-else class="q-mb-md">None yet! View a score and star it to see it here.</div>
      </template>
      <div v-if="(user as ProfileResponseDto).collections">
        <h6>Collections</h6>
        <q-card v-for="collection of (user as ProfileResponseDto).collections" class="q-mb-md">
          <q-card-actions class="row items-center justify-between no-wrap">
            <span class="">
              <h6 class="q-mt-none">{{collection.Name}}</h6>
              <span class="text-caption text-italic">{{ collection.items.length }}&nbsp;scores</span>
            </span>
            <q-btn icon="delete" color="negative" right class="text-body2 q-ma-xs" @click="promptDelete(collection.id)">&nbsp;Delete</q-btn>
          </q-card-actions>
          <q-separator />
          <ScoreSlider v-if="collection.items.length" :scoreArr="collection.items" />
          <q-card-section v-else>
            This collection is empty. View a score and add to this collection to view here.
          </q-card-section>
        </q-card>
      </div>
      <h6>
        <span v-if="user.uploads.length">Uploads:</span>
        <span v-else>No uploads yet.</span>
      </h6>
      <ScoreGrid :score-arr="user.uploads"></ScoreGrid>
    </div>
  </q-page>
</template>

<style lang="scss">
h4 {
  margin: 0px;
}
</style>

<script setup lang="ts">
import ScoreGrid, {
  type ScoreGridProps
} from "@/components/ScoreGrid.vue";
import { KlirosApi, ProfileResponseDto, PublicProfileResponseDto } from "@/types/api-client";
import { computed, onMounted, ref, watch } from "vue";
import { store } from "@/helpers/store";
import ScoreSlider from "@/components/ScoreSlider.vue";
import { useQuasar } from "quasar";

const $q = useQuasar();
const { userId } = defineProps<{
  userId: string;
}>();
const user = ref<ProfileResponseDto | PublicProfileResponseDto>();
const api = new KlirosApi();
const collectionCount = computed(() => {
  let profile = user.value;
  return profile && "collections" in profile ? profile.collections.length : undefined;
});
const favoriteCount = computed(() => {
  let profile = user.value;
  return profile && "favorites" in profile ? profile.favorites.length : undefined;
});
const currIsLogged = computed(() => {
  return store.isLoggedIn;
});
const collectionDelId = ref<number>();

async function getUser(logged: boolean) {
  console.log(`getUser - logged: ${logged}, currIsLogged: ${currIsLogged.value}`);
  if (logged && Number(userId) == store.user?.user.UserID) {
    // This refreshes the info to make sure we have any updates (favorites, collections, etc.)
    store.user = await api.getProfile();
    // Fixes errors that favorites doesn't exist (api doesn't return favorites[] at all if there are none)
    if (!store.user.favorites)
      store.user.favorites = [];
    user.value = store.user;
  }
  else
    user.value = await api.getProfile(Number(userId));
}

watch(currIsLogged, async (newVal, oldVal) => {
  if (typeof newVal === "boolean")
   getUser(newVal);
});

async function promptDelete(id: number) {
  collectionDelId.value = id;
  $q.dialog({
    title: "Confirm delete?",
    message: "Are you sure you want to remove this collection and remove all scores?",
    cancel: true
  }).onOk(deleteCollection);
}

async function deleteCollection() {
  if (collectionDelId.value) {
    let resp = await api.deleteCollection(collectionDelId.value);
    if (resp.deleted) {
      let id = store.user?.collections.findIndex(i => i.id == collectionDelId.value);
      if (id) {
        let delCol = store.user?.collections.splice(id, 1)[0];
        if (delCol) {
          $q.notify({ type: "positive", message: `Collection ${delCol.Name} deleted.`});
          return;
        }
      }
    }
  }
  $q.notify({ type: "negative", message: "Failed to delete collection." });
}

onMounted(() => {
  if (typeof currIsLogged.value === "boolean")
    getUser(currIsLogged.value);
});
</script>
