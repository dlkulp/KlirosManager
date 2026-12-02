<template>
  <q-page v-if="detail">
    <div class="center-stripe">
      <section class="lighten q-pa-md">
        <h4>{{ title }}</h4>
        <p v-if="!english">{{ detail.resource.DisplayName }}</p>
      </section>
      <section class="row no-wrap justify-between q-mb-xs">
        <q-btn to="/library" icon="arrow_back">Back to Library</q-btn>
        <div right>
          <q-btn
            v-if="store.isLoggedIn"
            :color="starred ? 'orange' : ''"
            :text-color="starred ? '' : 'orange'"
            :icon="starred ? 'star' : 'star_outline'"
            class="q-mr-sm"
            @click="starToggle(detail.resource.id)">
            &nbsp;&nbsp;<span v-if="starred">Un</span>Favorite
          </q-btn>
          <q-btn
            color="secondary"
            :href="detail.download_url"
            :download="`${detail.resource.DisplayName} - ${attribution}.pdf`"
            icon="download">
            Download
          </q-btn>
        </div>
      </section>
      <section class="row">
        <div id="score" class="col-xs-12 col-md-9 col-xl-10">
          <PdfViewer
              v-if="detail"
              :source="detail.file_url"
              style="width: 98%; margin:auto;"
              layout="single"
              :show-thumbnails="false"
              :enable-search="false"
              :enable-download="false"
              :lazy="true"
              :virtualization="true"
              :text-layer="false"
              theme="auto"
            />
        </div>
        <div id="info" class="col-xs-12 col-md-3 col-xl-2 q-pa-md text-body2">
          <h6>Uploaded by:</h6>
          <q-btn outline :to="`/profile/${detail.uploader.UserID}`" class="q-mt-sm q-mb-sm q-pl-sm q-pr-sm">
            <div class="row items-center no-wrap">
              <q-avatar left text-color="white" color="primary" rounded size="2rem">
                {{ detail.uploader_initials }}
              </q-avatar>
              <span class="text-center q-pa-sm text-capitalize text-caption">
                {{ detail.uploader.Name }}<br />
                <span class="text-caption text-weight-thin">Joined: {{ detail.uploader.JoinedAt }}</span>
              </span>
            </div>
          </q-btn>
          <div>
            Downloaded: {{ detail.resource.DownloadCount }} times
          </div>
          <div class="q-mt-md">
            <h6>At a glance:</h6>
            <q-card>
              <q-card-section>
                <template  v-for="(value, key) in detail.metadata" :key="key">
                  <p class="q-mb-xs text-caption text-weight-thin">{{ key }}</p>
                  <p class="">{{ value }}</p>
                </template>
              </q-card-section>
            </q-card>
          </div>
          <div class="q-mt-md" id="actions">
            <h6>Actions:</h6>
            <div class="">
              <template v-if="elevated">
                <q-btn icon="edit" color="info" class="text-body2 q-ma-xs" @click="setupEdit()">&nbsp;Edit</q-btn>
                <q-btn icon="delete" color="negative" class="text-body2 q-ma-xs" @click="promptDelete()">&nbsp;Delete</q-btn>
              </template>
              <q-btn icon="flag" color="warning" class="text-body2 q-ma-xs" @click="setupReport()">&nbsp;Report</q-btn>
            </div>
          </div>
        </div>
      </section>
    </div>
    <q-dialog v-model="edit">
      <q-card>
        <q-card-section>
          <edit-score
            :original-name="detail.resource.OriginalName"
            :score="item"
            :thumbnail_url="detail.resource.thumbnail_url || ''"
            :thumbnail_srcset="detail.resource.thumbnail_srcset || ''"
            :preview="false"
            :header="false"
            @update="update()" />
        </q-card-section>
      </q-card>
    </q-dialog>
    <q-dialog v-model="flagDialog">
      <q-card>
        <q-card-section>
          <h6 class="text-warning">Report this score</h6>
          <p class="text-caption text-italic">Please select a reason for reporting this score.</p>
          <q-select
            v-if="flagReasons"
            v-model="flagRequestDto.reason"
            :options="flagReasons.reasons"
            option-value="Code"
            option-label="DisplayMessage"
            label="Select a reason to report"
            emit-value
            map-otions
            filled
            dense
            color="warning"
          />
        </q-card-section>
        <q-card-section>
          <q-input
            v-model="flagRequestDto.notes"
            label="Additional information about your report"
            filled
            type="textarea"
            color="warning"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="Cancel" v-close-popup />
          <q-btn filled label="Submit" color="warning" @click="submitFlag()" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<style scoped lang="scss">
#info {
  height: auto !important;
}
</style>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ResourceDetailResponseDto, KlirosApi, UpdateResourceRequestDto, JsonValue, CreateFlagReportRequestDto, FlagReportReasonsResponseDto } from "@/types/api-client";
import { store } from "@/helpers/store";
import { PdfViewer } from "vue-pdfz";
import "vue-pdfz/style.css";
import { useRouter } from "vue-router";
import { useQuasar } from "quasar";
import EditScore from "@/components/EditScore.vue";

const { scoreId } = defineProps<{
  scoreId: string;
}>();
const $q = useQuasar();
const starred = ref<boolean>(false);
const router = useRouter();

const detail = ref<ResourceDetailResponseDto | null>(null);
const api = new KlirosApi();
const title = ref<string>();
const english = ref<boolean>(true);
const attribution = ref<string>();
const elevated = computed(() => {
  if (detail.value)
    return detail.value.uploader.UserID === store.user?.user.UserID
      || store.user?.user.UserType === "moderator"
      || store.user?.user.UserType === "admin";
  return false;
});
const edit = ref<boolean>(false);
const item = reactive<UpdateResourceRequestDto>({
  DisplayName: "",
  metadata: {}
});
const flagReasons = ref<FlagReportReasonsResponseDto>();
const flagDialog = ref<boolean>(false);
const flagRequestDto: CreateFlagReportRequestDto = reactive({
  reason: "",
  notes: ""
});

async function promptDelete() {
  $q.dialog({
    title: "Confirm delete?",
    message: "Are you sure you want to remove this score from the library? Files and saved relationships will remain.",
    cancel: true,
    persistent: true
  }).onOk(deleteRec);
}

async function deleteRec() {
  if (detail.value) {
    let resp = await api.deleteResource(detail.value.resource.id);
    if (resp.deleted)
      await router.replace("/library");
  }
}

async function starToggle(resourceId: number) {
  try {
    let resp = await api.toggleFavorite(resourceId);
    starred.value = resp.is_favorite;
  }
  catch (error) {
    console.log(error);
  }
}

function setupEdit() {
  if (detail.value)
    item.DisplayName = detail.value.resource.title;

  // Auto populate the item's metadata fields
  if (detail.value && item.metadata)
    for (let val in detail.value.metadata)
      item.metadata[val] = detail.value.metadata[val] as JsonValue;

  edit.value = true;
}

async function update() {
  let id = detail.value?.resource.id;
  if (item && id) {
    let resp = await api.updateResource(id, item);

    // Update page to reflect changes
    if (resp.status == "updated" && detail.value?.metadata)
      for (let val in item.metadata)
        if (item.metadata[val] !== "")
          detail.value.metadata[val] = item.metadata[val] as string;

    // Hide popup
    edit.value = false;
  }
}

function setupReport() {
  flagDialog.value = true;
  flagRequestDto.reason = "";
  flagRequestDto.notes = "";
}

async function submitFlag() {
  if (flagRequestDto.reason && detail.value)
    try {
      await api.reportResource(detail.value.resource.id, flagRequestDto);
      $q.notify({ type: "positive", message: "Report submitted successfully." });
      flagDialog.value = false;
    } catch (error) {
      console.log(error)
      $q.notify({ type: "negative", message: error instanceof Error ? error.message : "Failed to submit report." });
    }
  else
    $q.notify({ type: "warning", message: "Please select a reason for reporting." });
}

onMounted(async() => {
  try {
    console.log(store.user);
    detail.value = await api.getResource(Number(scoreId));
    english.value = detail.value.metadata?.["English Title"] === undefined;
    title.value = detail.value.metadata?.["English Title"] || detail.value.resource.title || "Untitled";
    attribution.value = detail.value.metadata?.["Composer"] || detail.value.metadata?.["Arranger"] || "Unknown";
    // Show date in prettier form
    let joinDate = new Date(detail.value.uploader.JoinedAt);
    detail.value.uploader.JoinedAt = `${joinDate.getMonth()+1}/${joinDate.getFullYear()}`;
    // check starred state
    if (store.user) {
      starred.value = store.user.favorites.filter(i => i.id === detail.value?.resource.id ).length > 0;
    }

    // Get flag reasons for reporting
    flagReasons.value = await api.getFlagReportReasons();
  } catch (error) {
    // detailStatus.textContent = error instanceof Error ? error.message : "The score could not be loaded.";
    // detailStatus.hidden = false;
    console.error(error);
  }
});
</script>
