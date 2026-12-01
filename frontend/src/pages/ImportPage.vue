<template>
  <q-page class="center-stripe">
    <div id="card-container" class="flex justify-center items-center column">
      <h4>Upload A Score</h4>
      <q-tabs v-model="tab" align="justify" class="text-secondary">
        <q-tab name="upload" icon="upload" label="Upload" />
        <q-tab name="metadata" icon="edit_note" label="Describe" />
        <q-tab name="review" icon="fact_check" label="Review" />
      </q-tabs>
      <q-tab-panels
        v-model="tab"
        animated
        transition-prev="jump-left"
        transition-next="jump-right"
      >
        <q-tab-panel name="upload">
          <div class="text-h4 q-mb-md">Choose a pdf score</div>
          <p class="text-subtitle">We'll check for exact or potential matches before adding it to our library.</p>
          <q-uploader
            url="/api/library/import/check"
            :send-raw="true"
            style="width: 100%"
            label="Upload PDF Scores"
            accept=".pdf, application/pdf"
            :hide-upload-btn="uploadHasError"
            @rejected="onRejected">
            <template v-slot:list="{ pickFiles, files, removeFile, canUpload }">
              <q-list>
                <q-item v-if="files.length == 0" clickable @click="pickFiles">
                  <q-item-section class="column justify-center text-center">
                    <q-item-label caption>Click here or drag and drop a file</q-item-label>
                    <q-item-label>
                      <q-btn outline class="text-bold" icon="add" color="primary"></q-btn>
                    </q-item-label>
                  </q-item-section>
                </q-item>
                <template v-else>
                  <q-item v-for="file in files" :key="file.__key">
                    <q-item-section class="col-xs-2">
                      <q-btn
                        v-if="canUpload && !uploadDuplicate && !uploadHasError"
                        size="12px"
                        flat
                        dense
                        icon="cloud_upload"
                        color="secondary"
                        @click="upload(file)"
                      >
                      Upload
                    </q-btn>
                    <q-btn
                        v-if="canUpload && uploadDuplicate"
                        size="12px"
                        flat
                        dense
                        icon="open_in_browser"
                        color="secondary"
                        :to="(uploadResp as ImportDuplicateResponseDto).duplicate?.detail_url || ''"
                      >
                      See Score
                    </q-btn>
                    </q-item-section>

                    <q-item-section>
                      <q-item-label class="full-width ellipsis text-italic text-caption">
                        {{ file.name }}
                      </q-item-label>
                      <q-item-label v-if="uploadHasError">
                        <!-- <span v-if="uploadResp?.status == 'rejected'">
                          This pdf does not seem to be sheet music.
                        </span> -->
                        <span v-if="uploadDuplicate">
                          We already have this exact pdf in our library.
                        </span>
                      </q-item-label>
                    </q-item-section>

                    <q-item-section v-if="file.__img" thumbnail class="gt-xs">
                      <img :alt="file.name" :src="file.__img.src" />
                    </q-item-section>

                    <q-item-section side>
                      <q-btn
                        size="12px"
                        flat
                        dense
                        icon="delete"
                        color="negative"
                        @click="deleteItem(removeFile, file)">
                        Delete
                      </q-btn>
                    </q-item-section>
                  </q-item>
                </template>
              </q-list>
            </template>
          </q-uploader>
        </q-tab-panel>
        <q-tab-panel name="metadata" id="metadata">
          <div class="text-h4">Describe your score</div>
          <p class="text-caption text-italic" v-if="uploaded">{{ uploaded.upload.OriginalName }}</p>
          <div v-if="uploaded" class="row q-col-gutter-md">
            <div class="col">
              <q-form v-if="metaDataDefs && item.metadata" class="row justify-start q-col-gutter-md">
                <q-input
                  class="col-xs-12"
                  filled
                  v-model="item.DisplayName"
                  label="Title"
                  :rules="[val => !!val || 'Required']"
                />
                <display-meta-data :metadata="metaDataDefs.metadata_fields" :item="item" />
              </q-form>
              <q-btn icon="save" style="margin-left: auto" color="secondary" label="Save Details" @click="update()" />
            </div>
            <div class="col-xs-8 col-md-auto text-center">
              <div class="sticky">
                <img height="600px" width="464px" :src="`${uploaded.upload.thumbnail_url}/600` " :src-set="uploaded.upload.thumbnail_srcset" />
              </div>
            </div>
          </div>
        </q-tab-panel>
        <q-tab-panel name="review">
          <div class="text-h4 q-mb-md">Review</div>
          <p v-if="!uploadDuplicate && !uploadHasError && uploaded">
            <q-icon name="check_circle" color="positive" />
            Everything looks good!
            <q-btn
              flat
              dense
              color="positive"
              :to="uploaded.upload.detail_url"
            >
              See score&nbsp;<q-icon name="arrow_forward" />
            </q-btn>
          </p>
          <p v-else-if="uploadDuplicate">
            These scores look like they might be the same. Please review the duplicates before continuing.
          </p>
        </q-tab-panel>
      </q-tab-panels>
    </div>
  </q-page>
</template>

<style lang="scss" scoped>
h1 {font-size: 3rem}
h2 {font-size: 2rem}
h4 {margin: 2rem 0rem 1rem}
</style>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { KlirosApi, ImportCheckResponseDto, ImportDuplicateResponseDto, SiteMetadataResponseDto, ImportCreatedResponseDto, UpdateResourceRequestDto, MetadataDto, JsonValue } from "@/types/api-client";
import { useQuasar } from "quasar";
import DisplayMetaData from "@/components/DisplayMetaData.vue";

const $q = useQuasar();
const api = new KlirosApi();
const tab = ref<string>("upload");
const uploadHasError = ref<boolean>(false);
const uploadDuplicate = ref<boolean>(false);
const uploadResp = ref<ImportCheckResponseDto>();
const uploaded = ref<ImportCreatedResponseDto>();
const metaDataDefs = ref<SiteMetadataResponseDto>();
const item = reactive<UpdateResourceRequestDto>({
  DisplayName: "",
  metadata: {}
});

// Upload functions
function onRejected(rejectedEntries: any[]) {
  $q.notify({
    type: 'negative',
    message: `Please upload pdf's only.`
  })
}

async function upload(file: File) {
  uploadResp.value = await api.checkImport({file, filename: file.name});
  console.log(uploadResp.value)
  if (uploadResp.value.status !== "created") {
    uploadHasError.value = true;
    if(uploadResp.value.status == 'duplicate' && (uploadResp.value as ImportDuplicateResponseDto).match_type == 'sha256')
      uploadDuplicate.value = true;
  }
  else {
    uploaded.value = uploadResp.value;
    setupMetaData();
  }
}

function deleteItem(uploaderDelete: (file: File) => void, file: File) {
  uploadHasError.value = false;
  uploadResp.value = undefined;
  uploadDuplicate.value = false;
  uploaded.value = undefined;
  uploaderDelete(file);
}

// Metadata functions
async function setupMetaData() {
  // Get metadata defs
  metaDataDefs.value = await api.getSiteMetadata();
  if (uploaded.value)
    item.DisplayName = uploaded.value.upload.title;
  if (!item.metadata)
    item.metadata = {};

  // Quasar needs default values for the form fields to load and render properly
  for (let data of metaDataDefs.value.metadata_fields) {
    let val: any;
    if (data.Type == "string" || data.Type == "date")
      val = "";
    else if (data.Type == "number")
        val = 0;
    item.metadata[data.Name] = val;
  }

  // Auto populate the item's metadata fields coming from the inferred set
  if (uploaded.value)
    for (let val in uploaded.value.upload.metadata)
      item.metadata[val] = uploaded.value.upload.metadata[val] as JsonValue;
  tab.value = "metadata";

  // Vue is inserting a node that I can't seem to query in the scoped css
  // This seems to be the best way to allow the image of the score to be sticky
  let pain = document.querySelector(".q-panel.scroll");
  if (pain)
    pain.setAttribute("style", "overflow: visible")
}

async function update() {
  let id = (uploadResp.value as ImportCreatedResponseDto).upload.id;
  if (item) {
    await api.updateResource(id, item);
    tab.value = "review";
    if (uploaded.value?.errors.length !== 0 && uploaded.value?.matches.length !== 0)
      uploadHasError.value = true;
    else if (uploaded.value.matches.length > 0)
      uploadDuplicate.value = true;
  }
}

onMounted(async () => {});
</script>
