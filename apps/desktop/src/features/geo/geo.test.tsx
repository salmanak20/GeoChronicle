import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GeoWorkspace, RoutePointList } from "./GeoWorkspace";

const { invoke, mapClick, routePreview } = vi.hoisted(() => ({ invoke: vi.fn(), mapClick: vi.fn(), routePreview: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));
vi.mock("leaflet", () => {
  const layer = { addTo: () => layer, bindTooltip: () => layer };
  const map = { setView: () => map, getCenter: () => ({ lat: 20, lng: 0 }), getZoom: () => 2, remove: () => {}, on: (event:string, handler:(event:{latlng:{lng:number;lat:number}})=>void) => { if(event === "click") mapClick.mockImplementation(handler); return map; } };
  return { default: { map: () => map, geoJSON: () => layer, layerGroup: () => { const group={addTo:()=>group,clearLayers:()=>{}}; return group; }, circleMarker: () => layer, polyline: (...args:unknown[]) => {routePreview(...args);return layer;} } };
});

describe("Geographic Workspace", () => {
  const scene={id:7,name:"Acceptance scene",storyboard_scene_id:null,center_lat:20,center_lon:0,zoom:2,bearing:0,pitch:0,markers:[],routes:[],regions:[],layers:[]};
  beforeEach(() => { invoke.mockReset(); mapClick.mockReset(); routePreview.mockReset(); invoke.mockImplementation((command:string) => Promise.resolve(command === "get_geo_context" ? { storyboard_scenes: [] } : command === "create_geo_scene" ? scene : [])); });
  it("loads the project map and reports offline attribution", async () => {
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    expect(await screen.findByRole("heading", { name: /Geographic Workspace/ })).toBeTruthy();
    expect(screen.getByText(/Offline reference map · Natural Earth/)).toBeTruthy();
    await waitFor(() => expect(invoke).toHaveBeenCalledWith("list_geo_scenes", { projectId: 12 }));
  });
  it("creates a project place after validating its coordinates", async () => {
    const user=userEvent.setup();
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.type(screen.getByLabelText("Managed place name"),"Vienna");
    await user.type(screen.getByLabelText("Managed latitude"),"48.2");
    await user.type(screen.getByLabelText("Managed longitude"),"16.3");
    await user.click(screen.getByRole("button",{name:"Create place"}));
    await waitFor(()=>expect(invoke).toHaveBeenCalledWith("create_geo_place",expect.objectContaining({projectId:12,payload:expect.objectContaining({name:"Vienna",latitude:48.2,longitude:16.3})})));
  });
  it("rejects invalid place coordinates before calling IPC", async () => {
    const user=userEvent.setup();
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.type(screen.getByLabelText("Managed place name"),"Outside latitude");
    await user.type(screen.getByLabelText("Managed latitude"),"91");
    await user.type(screen.getByLabelText("Managed longitude"),"16");
    await user.click(screen.getByRole("button",{name:"Create place"}));
    expect(await screen.findByRole("alert")).toHaveTextContent(/latitude from -90 to 90/);
    expect(invoke).not.toHaveBeenCalledWith("create_geo_place",expect.anything());
  });
  it("rejects an incomplete route before saving", async () => {
    const user=userEvent.setup();
    invoke.mockImplementation((command:string) => Promise.resolve(command === "get_geo_context" ? { storyboard_scenes: [] } : command === "create_geo_scene" || command === "list_geo_scenes" ? [scene] : []));
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.click(await screen.findByRole("button",{name:"New scene"}));
    await user.type(screen.getByLabelText("Route name"),"Too short");
    await user.clear(screen.getByLabelText("Route points JSON"));
    await user.type(screen.getByLabelText("Route points JSON"),"[[1,2]]");
    await user.click(screen.getByRole("button",{name:"Save route points"}));
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least two valid/);
    expect(invoke).not.toHaveBeenCalledWith("create_geo_route",expect.anything());
  });
  it("rejects malformed region GeoJSON before saving", async () => {
    const user=userEvent.setup();
    invoke.mockImplementation((command:string) => Promise.resolve(command === "get_geo_context" ? { storyboard_scenes: [] } : command === "create_geo_scene" || command === "list_geo_scenes" ? [scene] : []));
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.click(await screen.findByRole("button",{name:"New scene"}));
    await user.type(screen.getByLabelText("Region name"),"Broken shape");
    await user.clear(screen.getByLabelText("Region geometry JSON"));
    await user.type(screen.getByLabelText("Region geometry JSON"),"not-json");
    await user.click(screen.getByRole("button",{name:"Save region"}));
    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid JSON/);
    expect(invoke).not.toHaveBeenCalledWith("create_geo_region",expect.anything());
  });
  it("creates layers through project-scoped IPC", async () => {
    const user=userEvent.setup();
    invoke.mockImplementation((command:string) => Promise.resolve(command === "get_geo_context" ? { storyboard_scenes: [] } : command === "create_geo_scene" || command === "list_geo_scenes" ? [scene] : []));
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.click(await screen.findByRole("button",{name:"New scene"}));
    await user.type(screen.getByLabelText("Layer name"),"Travel notes");
    await user.click(screen.getByRole("button",{name:"Add"}));
    await waitFor(()=>expect(invoke).toHaveBeenCalledWith("create_geo_layer",expect.objectContaining({projectId:12,sceneId:7,payload:expect.objectContaining({name:"Travel notes",layer_type:"custom"})})));
  });
  it("shows backend errors without losing the workspace", async () => {
    invoke.mockImplementation((command:string) => command === "get_geo_context" ? Promise.resolve({storyboard_scenes:[]}) : Promise.reject(new Error("backend unavailable")));
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/backend unavailable/);
    expect(screen.getByRole("heading",{name:/Geographic Workspace/})).toBeTruthy();
  });
  it("collects map-click route points in order and saves the preview geometry", async () => {
    const user=userEvent.setup();
    invoke.mockImplementation((command:string) => Promise.resolve(command === "get_geo_context" ? { storyboard_scenes: [] } : command === "create_geo_scene" || command === "list_geo_scenes" ? [scene] : []));
    render(<GeoWorkspace projectId={12} onBack={() => {}} />);
    await user.click(await screen.findByRole("button",{name:"New scene"}));
    await user.click(screen.getByRole("button",{name:"Add route points on map"}));
    act(()=>mapClick({latlng:{lng:10.25,lat:20.5}}));
    act(()=>mapClick({latlng:{lng:11.75,lat:21.5}}));
    expect(routePreview).toHaveBeenCalledWith([[20.5,10.25],[21.5,11.75]],expect.objectContaining({dashArray:"6 5"}));
    await user.type(screen.getByLabelText("Route name"),"Test route");
    await user.click(screen.getByRole("button",{name:"Save route points"}));
    await waitFor(()=>expect(invoke).toHaveBeenCalledWith("create_geo_route",expect.objectContaining({projectId:12,sceneId:7,payload:expect.objectContaining({name:"Test route",points:[[10.25,20.5],[11.75,21.5]]})})));
  });
  describe("storyboard association", () => {
    const row={id:60,title:"Vienna",scene_number:1,storyboard_id:70,storyboard_title:"Danube corridor"};
    let linked:number|null;
    beforeEach(() => {
      linked=null;
      invoke.mockImplementation(async (command:string,args:{storyboardSceneId:number|null}) => {
        if(command==="get_geo_context")return {storyboard_scenes:[row]};
        if(command==="set_geo_storyboard_scene"){linked=args.storyboardSceneId;return null;}
        return command==="list_geo_scenes"?[{...scene,storyboard_scene_id:linked,storyboard_scene_info:linked?row:null}]:[];
      });
    });
    it("links a storyboard scene and removes the link again", async () => {
      const user=userEvent.setup();
      render(<GeoWorkspace projectId={12} onBack={() => {}} />);
      const select=screen.getByLabelText("Storyboard scene");
      expect(select).toBeDisabled();
      await waitFor(()=>expect(select).toBeEnabled());
      expect(screen.getByRole("group",{name:"Danube corridor"})).toBeInTheDocument();
      expect(screen.queryByRole("button",{name:"Remove association"})).not.toBeInTheDocument();
      await user.selectOptions(select,"60");
      expect(await screen.findByText("Storyboard association saved.")).toBeInTheDocument();
      expect(invoke).toHaveBeenCalledWith("set_geo_storyboard_scene",{projectId:12,sceneId:7,storyboardSceneId:60});
      expect(select).toHaveValue("60");
      expect(screen.getAllByText("Linked to storyboard scene 1: Vienna").length).toBeGreaterThan(0);
      await user.click(screen.getByRole("button",{name:"Remove association"}));
      expect(await screen.findByText("Storyboard association removed.")).toBeInTheDocument();
      expect(invoke).toHaveBeenCalledWith("set_geo_storyboard_scene",{projectId:12,sceneId:7,storyboardSceneId:null});
      expect(select).toHaveValue("");
    });
    it("keeps the saved link and reports the error when a change is rejected", async () => {
      const user=userEvent.setup();
      linked=60;
      const load=invoke.getMockImplementation()!;
      invoke.mockImplementation((command:string,args:unknown)=>command==="set_geo_storyboard_scene"?Promise.reject("Storyboard scene not found in this project (HTTP 422)"):load(command,args));
      render(<GeoWorkspace projectId={12} onBack={() => {}} />);
      await user.click(await screen.findByRole("button",{name:"Remove association"}));
      expect(await screen.findByRole("alert")).toHaveTextContent(/not found in this project/);
      expect(screen.getByLabelText("Storyboard scene")).toHaveValue("60");
    });
    it("explains an empty project and recovers from a failed load", async () => {
      const user=userEvent.setup();
      let attempts=0;
      invoke.mockImplementation((command:string)=>command!=="get_geo_context"?Promise.resolve(command==="list_geo_scenes"?[scene]:[]):attempts++===0?Promise.reject("Backend is disconnected"):Promise.resolve({storyboard_scenes:[]}));
      render(<GeoWorkspace projectId={12} onBack={() => {}} />);
      expect(await screen.findByRole("alert")).toHaveTextContent(/could not be loaded/);
      await user.click(screen.getByRole("button",{name:"Retry"}));
      expect(await screen.findByText(/No storyboard scenes in this project/)).toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });
  it("selects ordered route points and offers insertion between existing points", async () => {
    const user=userEvent.setup();
    const changed=vi.fn();
    const selected=vi.fn();
    const insert=vi.fn();
    render(<RoutePointList pointsJson="[[1,2],[3,4],[5,6]]" onChange={changed} selectedIndex={1} onSelect={selected} onInsertAfter={insert} insertAfterIndex={null} />);
    expect(screen.getByRole("heading",{name:"Route draft points · 3"})).toBeTruthy();
    expect(screen.getByText("Point 2 · 4, 3")).toHaveAttribute("aria-pressed","true");
    await user.click(screen.getAllByRole("button",{name:"Insert after"})[1]);
    expect(insert).toHaveBeenCalledWith(1);
    await user.click(screen.getAllByRole("button",{name:"Remove point"})[1]);
    expect(changed).toHaveBeenCalledWith("[[1,2],[5,6]]");
  });
});
