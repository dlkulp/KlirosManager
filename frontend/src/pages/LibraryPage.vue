<template>
  <q-page id="librarySearch">
    <h4 class="text-center">Library</h4>
    <div class="row justify-center items-start">
      <section id="search" class="col-xs-3 col-md-2 sticky">
        <h4 class="text-center no-margin-top">Search Library</h4>
        <q-input
          v-model="query"
          label="Title, composer, etc"
          filled
        />
        <h4 class="text-center">Metadata</h4>
        <q-list v-if="facets">
          <template v-for="(facet, index) in facets.facets">
            <q-item v-if="facet.length">
              <q-select class="col-xs-12"
                v-model="searchFacets[index]"
                clearable
                :options="facet"
                :label="index"
                filled
              />
            </q-item>
          </template>
        </q-list>
      </section>
      <section id="card-container" :class="`col-9 ${emptyMessage ? 'self-center' : ''}`">
        <p class="text-center" v-if="emptyMessage">{{ emptyMessage }}</p>
        <ScoreGrid :skeleton="loading" justify="center" :large-items="true" :score-arr="allWorks || []"></ScoreGrid>
        <q-pagination
          v-if="pageCount > 1"
          v-model="page"
          :max="pageCount"
          :max-pages="7"
          @update:model-value="loadWorks"
        />
      </section>
    </div>
  </q-page>
</template>

<style lang="scss" scoped>
h1 {font-size: 3rem}
h2 {font-size: 2rem}
h4 {margin: 2rem 0rem 1rem}
.center-stripe {
  max-width: 1440px !important;
}
#librarySearch {
  max-width: 2025px;
}
.no-margin-top {
  margin-top: 0px;
}
</style>

<script setup lang="ts">
import ScoreGrid, {
  type ScoreGridProps
} from "@/components/ScoreGrid.vue";
import { onMounted, reactive, ref, watch } from "vue";
import { ResourceWithMetadataDto, KlirosApi, SearchFacetsResponseDto } from "@/types/api-client";
import { debounce } from "quasar";

const allWorks = ref<ResourceWithMetadataDto[]>();
const emptyMessage = ref("");
const page = ref(1);
const pageCount = ref(0);
const api = new KlirosApi();
let requestSequence = 0;
const query = ref<string>("");
const facets = ref<SearchFacetsResponseDto>();
const searchFacets = reactive<Record<string, string>>({});
const loading = ref<boolean>(true);

watch([query, searchFacets], async() => {
  loadWorks();
});

const loadWorks = debounce(async () => {
  loading.value = true;
  const sequence = ++requestSequence;
  emptyMessage.value = "";
  try {
    const result = await api.search({ q:query.value, filters: searchFacets, page: page.value, page_size: 24 });
    if (sequence !== requestSequence) return;
    allWorks.value = result.results;
    page.value = result.page;
    pageCount.value = result.page_count;
    if (allWorks.value.length === 0) {
      emptyMessage.value = "Lord, have mercy! No results found. Perhaps try searching again, and again, in peace.";
    }
    loading.value = false;
  } catch {
    if (sequence !== requestSequence) return;
    allWorks.value = undefined;
    emptyMessage.value = "Library could not be loaded.";
    loading.value = false;
  }
}, 500);

onMounted(async () => {
  loadWorks();
  facets.value = await api.getSearchFacets();
});
</script>
