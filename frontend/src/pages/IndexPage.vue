<template>
  <q-page class="center-stripe">
    <header class="flex justify-center items-center column q-mb-sm">
      <h1>Welcome to Open Kliros!</h1>
    </header>

    <q-card class="q-mt-xl">
      <q-card-section class="row justify-center">
        <div class="text-h6">This is a free and open source project to make finding Orthodox music faster and easier. Uploaded scores are revied by our mod team and searchable by multiple metadata fields. Add scores to collections, star them, or download them as you need for your choir. Making a free account allows you to upload your scores and easily share them with others.</div>
        <q-btn class="q-mt-md" outline to="/library" color="primary">Browse full library →</q-btn>
      </q-card-section>
      <q-card-section>
        <div id="card-container" class="flex justify-center">
          <h4>Recent Additions</h4>
          <p v-if="emptyMessage">{{ emptyMessage }}</p>
          <ScoreGrid v-if="recentWorks" justify="center" :score-arr="recentWorks"></ScoreGrid>
        </div>
      </q-card-section>
    </q-card>


  </q-page>
</template>

<style lang="scss" scoped>
h1 {font-size: 3rem}
h2 {font-size: 2rem}
</style>

<script setup lang="ts">
import ScoreGrid from "@/components/ScoreGrid.vue";
import { onMounted, ref } from "vue";
import { ResourceWithMetadataDto, KlirosApi } from "@/types/api-client";

const recentWorks = ref<ResourceWithMetadataDto[]>();
const emptyMessage = ref("");
const api = new KlirosApi();

onMounted(async () => {
  try {
    recentWorks.value = (await api.getLatest()).recent_works;
    if (recentWorks.value.length === 0) {
      emptyMessage.value = "Nothing to see here!";
    }
  } catch {
    emptyMessage.value = "Recent works could not be loaded.";
  }
});
</script>
