import { Composition } from 'remotion'
import { Discard as BakeoffDiscard } from './Bakeoff'
import { Licita, TOTAL_FRAMES } from './Licita'
import { FPS } from './script'

export const Root = () => (
  <>
    <Composition id="Licita" component={Licita} durationInFrames={TOTAL_FRAMES} fps={FPS} width={1920} height={1080} />
    {/* the 20 s bake-off scene, kept as rendered for ADR-0010 */}
    <Composition id="Bakeoff" component={BakeoffDiscard} durationInFrames={20 * 30} fps={30} width={1920} height={1080} />
  </>
)
