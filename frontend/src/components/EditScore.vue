<template>
  <div class="editScore">
    <h4 v-if="header">Describe your score</h4>
    <p class="text-caption text-italic" v-if="header">{{ originalName }}</p>
    <div v-if="score" class="row q-col-gutter-md">
      <div class="col">
        <q-form v-if="metadataDefs && score.metadata" class="row justify-start q-col-gutter-md">
          <q-input
            class="col-xs-12"
            filled
            v-model="score.DisplayName"
            label="Title"
            :rules="[val => !!val || 'Required']"
          />
          <template v-if="score.metadata" v-for="field in metadata" :key="field.Name">
            <q-select v-if="field.Type == 'string' && field.Options"
              class="col-xs-12 col-md-6"
              filled
              :label="field.Name"
              :options="field.Options"
              :rules="[val => field.Required ? !!val : true || 'Required']"
              v-model="score.metadata[field.Name]"
            />
            <q-input v-else-if="field.Type == 'string' || field.Type == 'number'"
              class="col-xs-12 col-md-6"
              filled
              v-model="score.metadata[field.Name] as string"
              :rules="[val => field.Required ? !!val : true || 'Required']"
              :label="field.Name"
            />
            <q-input class="col-xs-12 col-md-6" v-else-if="field.Type == 'date'" filled :label="field.Name" v-model="score.metadata[field.Name] as string" mask="date" :rules="[val => field.Required ? !!val : true || 'Required']">
              <template #append>
                <q-icon name="event" class="cursor-pointer">
                  <q-popup-proxy cover transition-show="scale" transition-hide="scale">
                    <q-date :years-in-month-view="false" v-model="score.metadata[field.Name] as string">
                      <div class="row items-center justify-end">
                        <q-btn v-close-popup label="Close" color="primary" flat />
                      </div>
                    </q-date>
                  </q-popup-proxy>
                </q-icon>
              </template>
            </q-input>
          </template>
        </q-form>
        <div class="row justify-center">
          <q-btn icon="save" color="secondary" label="Save Details" @click="$emit('update')" />
        </div>
      </div>
      <div v-if="preview" class="col-xs-8 col-md-auto text-center">
        <div class="sticky">
          <img height="600px" width="464px" :src="`${thumbnail_url}/600` " :src-set="thumbnail_srcset" />
        </div>
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
h4 {
  margin-top: 0px;
}
</style>

<script setup lang="ts">
import { KlirosApi, MetadataDefinitionDto, SiteMetadataResponseDto, UpdateResourceRequestDto } from '@/types/api-client';
import { onMounted, ref } from 'vue';

export interface EditScore {
  score: UpdateResourceRequestDto,
  originalName: string,
  thumbnail_url: string,
  thumbnail_srcset: string,
  preview?: boolean,
  header?: boolean,
}

const emit = defineEmits(['update']);
const props = withDefaults(defineProps<EditScore>(), {
  preview: true,
  header: true
});
const api = new KlirosApi();

// Get metadata defs
const metadataDefs = ref<SiteMetadataResponseDto>();
const metadata = ref<MetadataDefinitionDto[]>();

onMounted(async() => {
  metadataDefs.value = await api.getSiteMetadata();
  metadata.value = metadataDefs.value?.metadata_fields
  // Quasar needs default values for the form fields to load and render properly
  if (props.score.metadata && metadataDefs.value) {
    for (let data of metadataDefs.value.metadata_fields) {
      let val: any = props.score.metadata[data.Name];
      if (!val) {
        if (data.Type == "string" || data.Type == "date")
          val = "";
        else if (data.Type == "number")
            val = 0;
        props.score.metadata[data.Name] = val;
      }
    }

    metadata.value.sort((a,b) => {
      if (a.Core == true && b.Core == false)
        return -1;
      else if (a.Core == false && b.Core == true)
        return 1;
      else if (!props.score.metadata?.[a.Name] && props.score.metadata?.[b.Name])
        return 1;
      else if (props.score.metadata?.[a.Name] && !props.score.metadata?.[b.Name])
      return -1;
      else return 0;
    });
  }

})
</script>
