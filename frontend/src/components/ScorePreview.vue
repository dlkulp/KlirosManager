<template>
  <q-btn flat class="item q-pt-sm q-pb-md" :width="large ? '390px' : 'unset'" :to="score?.detail_url">
    <q-card>
      <q-card-section>
        <img
          v-if="!skeleton && score"
          :src="score.thumbnail_url || ''"
          :srcset="score.thumbnail_srcset || ''"
          sizes="(max-width: 600px) 45vw, (max-width: 900px) 30vw, 300px"
          alt="Score thumbnail"
          loading="lazy"
          :width="large ? 350 : 232"
           />
        <q-skeleton v-else square :width="large ? '350px' : '232px'" :height="large ? '452px' : '300px;'" />
      </q-card-section>
      <q-card-section class="title-section column justify-center">
        <div class="text-center">
          <span v-if="!skeleton && score">{{ score.title || score.OriginalName || "Untitled" }}</span>
          <q-skeleton v-else type="text"></q-skeleton>
        </div>
        <p text-caption class="light text-weight-thin">
          <span v-if="!skeleton && score">{{ getAttribution(score.metadata) }}</span>
          <q-skeleton v-else type="text"></q-skeleton>
        </p>
      </q-card-section>
    </q-card>
  </q-btn>
</template>

<style lang="scss">
.item {
  text-transform: none;
  padding: 5px;
  margin: 5px 2.5px;
}
.title-section {
  padding-top: 0px;
}
.title-section div {
  font-size: 1.15rem;
  font-weight: bold;
  width: 207px;
  height: 1.25em;
  margin: auto;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
</style>

<script setup lang="ts">
import { MetadataDto, ResourceWithMetadataDto } from '@/types/api-client';

export interface ScorePreviewProps {
  score?: ResourceWithMetadataDto;
  large?: boolean;
  skeleton?: boolean;
}

withDefaults(defineProps<ScorePreviewProps>(), {
  large: false,
  skeleton: false
});

function getAttribution(metaData: MetadataDto) {
  if (metaData?.Composer)
    return `By ${metaData.Composer}`;
  else if (metaData?.Arranger)
    return `Arr. ${metaData.Arranger}`;
  else
    return "Unknown Composer";
}
</script>
