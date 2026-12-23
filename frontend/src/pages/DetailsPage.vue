<template>
  <q-page v-if="detail">
    <div class="center-stripe">
      <section class="lighten q-pa-md">
        <h4>{{ title }}</h4>
        <p v-if="!english">{{ detail.resource.DisplayName }}</p>
      </section>
      <section class="row no-wrap justify-between q-mb-sm">
        <q-btn to="/library" icon="arrow_back">Back to Library</q-btn>
        <div right>
          <q-btn
            v-if="store.isLoggedIn"
            color="info"
            icon="library_add"
            class="q-mr-sm"
            @click="setupCollections()">
            &nbsp;&nbsp;Add to Collection
          </q-btn>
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
              :src="detail.file_url"
              style="width: 98%; height: 850px; margin:auto;"
              />
              <!-- layout="single"
              :show-thumbnails="false"
              :enable-search="false"
              :enable-download="false"
              :lazy="true"
              :virtualization="true"
              :text-layer="false"
              theme="auto" -->
        </div>
        <div id="info" class="col-xs-12 col-md-3 col-xl-2 q-pa-md text-body2">
          <h6>Uploaded by:</h6>
          <q-btn outline :to="`/profile/${detail.uploader.UserID}`" class="q-mt-sm q-mb-sm q-pl-sm q-pr-sm">
            <div class="row items-center no-wrap">
              <q-avatar left text-color="white" color="primary" rounded size="2rem">
                {{ detail.uploader_initials }}
              </q-avatar>
              <span class="text-center q-pa-sm text-capitalize text-caption">
                <span class="text-underline">{{ detail.uploader.Name }}</span><br />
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
                  <p>{{ value }}</p>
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
            map-options
            filled
            dense
            color="warning"
          />
        </q-card-section>
        <q-card-section>
          <q-input
            v-model="flagRequestDto.notes"
            label="Additional info about your report"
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
    <q-dialog v-model="collectionDialog">
      <q-card>
        <q-card-section>
          <div v-if="activeCollections.length">
            Currently in:
            <template v-for="item in activeCollections">
              <q-chip outline color="info" icon="clear" @click="removeCollection(item.id)">{{ item.Name  }}</q-chip>
            </template>
            <q-separator />
          </div>
          <p class="text-caption" v-if="userCollections.length">Choose a collection to save this score to or create a new collection.</p>
          <span v-else>Create a new collection to add this score to.</span>
          <template v-if="userCollections.length">
            <h6 class="text-info">Add to...</h6>
            <q-select
              v-model="collectionId"
              :options="userCollections"
              option-value="id"
              option-label="Name"
              label="Select a collection"
              emit-value
              map-options
              filled
              color="info"
            />
            <br />
          </template>
          <h6 class="text-info">
            <span v-if="store.user?.collections.length && userCollections.length">Or&nbsp;</span>Make a New Collection
          </h6>
          <q-input
            v-model="newCollectionName"
            label="New Collection Name"
            maxlength="50"
            filled
            color="info"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn color="positive" align="right" icon="add" @click="addCollection()">
            <span v-if="!store.user?.collections.length">&nbsp;Create and</span>&nbsp;Add
          </q-btn>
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
import { ResourceDetailResponseDto, KlirosApi, UpdateResourceRequestDto, JsonValue, CreateFlagReportRequestDto, FlagReportReasonsResponseDto, ResourceCollectionRequestDto, ProfileCollectionDto } from "@/types/api-client";
import { store } from "@/helpers/store";
import PdfViewer from "@/components/PdfViewer.vue";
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
const collectionDialog = ref<boolean>(false);
const newCollectionName = ref<string>("");
const collectionId = ref<number>();
const activeCollections = computed(() => {
  if (store.user?.collections)
    return store.user.collections.filter(i => i.items.filter(e => e.id==detail.value?.resource.id).length);
  else return [];
});
const userCollections = computed(() => {
  if (store.user?.collections)
    return store.user.collections.filter(i => i.items.filter(e => e.id==detail.value?.resource.id).length == 0);
  else return [];
});

async function promptDelete() {
  $q.dialog({
    title: "Confirm delete?",
    message: "Are you sure you want to remove this score from the library? Files and saved relationships will remain.",
    cancel: true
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
      $q.notify({ type: "negative", message: error instanceof Error ? error.message : "Failed to submit report." });
    }
  else
    $q.notify({ type: "warning", message: "Please select a reason for reporting." });
}

async function setupCollections() {
  collectionDialog.value = true;
}

async function addCollection() {
  if (newCollectionName.value && detail.value) {
    let req: ResourceCollectionRequestDto = {
      new_collection_name: newCollectionName.value,
      action: "add"
    };
    let resp = await api.saveResourceCollection(detail.value?.resource.id, req);
    if (resp.added && resp.changed && resp.collection == newCollectionName.value) {
      $q.notify({type: "success", message: `Score added to ${resp.collection}`});
      newCollectionName.value = "";
      collectionDialog.value = false;

      // Keep state correct
      store.user?.collections.push({
        CreationDate: new Date().toString(),
        Name: resp.collection,
        Public: false,
        UserId: store.user.user.UserID,
        id: resp.collection_id,
        items: [{
          ...detail.value.resource,
          metadata: detail.value.metadata
        }]
      });
    }
    else
      $q.notify({type: "negative", message: "Failed to save."});
  }
  else if (collectionId.value && detail.value) {
    let req: ResourceCollectionRequestDto = {
      collection_id: collectionId.value,
      action: "add"
    };
    let resp = await api.saveResourceCollection(detail.value?.resource.id, req);

    // Keep the state correct
    if (resp.added && resp.changed) {
      store.user?.collections.find(i => i.id == resp.collection_id)?.items.push({
        ...detail.value.resource,
        metadata: detail.value.metadata
      });
      collectionId.value = undefined;
    }
  }
}

async function removeCollection(id: number) {
  if (detail.value?.resource.id) {
    let resp = await api.removeCollectionItem(id, detail.value.resource.id);
    if (resp.removed && store.user?.collections)
      for (let col of store.user.collections) {
        if (col.id == id) {
          let i = col.items.findIndex(obj => obj.id == resp.resource_id);
          col.items.splice(i, 1);
        }
      }
  }
}

onMounted(async() => {
  try {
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
