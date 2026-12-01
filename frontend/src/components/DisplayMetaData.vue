<template >
  <template v-if="item.metadata" v-for="field in metadata" :key="field.Name">
    <q-select v-if="field.Type == 'string' && field.Options"
      class="col-xs-12 col-md-6"
      filled
      :label="field.Name"
      :options="field.Options"
      :rules="[val => field.Required ? !!val : true || 'Required']"
      v-model="item.metadata[field.Name]"
    />
    <q-input v-else-if="field.Type == 'string'"
      class="col-xs-12 col-md-6"
      filled
      v-model="item.metadata[field.Name] as string"
      :rules="[val => field.Required ? !!val : true || 'Required']"
      :label="field.Name"
    />
    <q-input v-else-if="field.Type == 'number'"
      class="col-xs-12 col-md-6"
      filled
      v-model="item.metadata[field.Name] as number"
      :rules="[val => field.Required ? !!val : true || 'Required']"
      :label="field.Name"
    />
    <q-input class="col-xs-12 col-md-6" v-else-if="field.Type == 'date'" filled :label="field.Name" v-model="item.metadata[field.Name] as string" mask="date" :rules="[val => field.Required ? !!val : true || 'Required']">
      <template #append>
        <q-icon name="event" class="cursor-pointer">
          <q-popup-proxy cover transition-show="scale" transition-hide="scale">
            <q-date :years-in-month-view="false" v-model="item.metadata[field.Name] as string">
              <div class="row items-center justify-end">
                <q-btn v-close-popup label="Close" color="primary" flat />
              </div>
            </q-date>
          </q-popup-proxy>
        </q-icon>
      </template>
    </q-input>
  </template>
</template>

<script setup lang="ts">
import { MetadataDefinitionDto, UpdateResourceRequestDto } from '@/types/api-client';

export interface DisplayMetaDataProps {
  metadata: MetadataDefinitionDto[],
  item: UpdateResourceRequestDto
}

const props = defineProps<DisplayMetaDataProps>();
if(props.item.metadata)
  props.metadata.sort((a,b) => {
    if (a.Core == true && b.Core == false)
      return -1;
    else if (a.Core == false && b.Core == true)
      return 1;
    else if (!props.item.metadata?.[a.Name] && props.item.metadata?.[b.Name])
      return 1;
    else if (props.item.metadata?.[a.Name] && !props.item.metadata?.[b.Name])
     return -1;
    else return 0;
})
</script>
